"""可选联网集成审计：三个工具按 list -> toc -> content 链路运行并保留完整结果。

运行：RUN_LIVE_TESTS=1 PYTHONPATH=src .venv/bin/python -m pytest -q -m live
可选固定随机种子：AUDIT_SEED=123 RUN_LIVE_TESTS=1 PYTHONPATH=src .venv/bin/python -m pytest -q -m live
"""

import asyncio
import json
import os
import random
import secrets
import traceback
from datetime import datetime, timezone
from pathlib import Path

import pytest

from runoob_mcp import server

OUTPUT_DIR = Path(__file__).resolve().parents[1] / "test-results"
TUTORIAL_SAMPLE_SIZE = 3
CHAPTER_SAMPLE_SIZE = 3
PAGE_SIZE = 200


def _error_record(exc: Exception) -> dict:
    return {"error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()}


async def _run_audit() -> dict:
    seed_text = os.environ.get("AUDIT_SEED")
    seed = int(seed_text) if seed_text is not None else secrets.randbits(64)
    rng = random.Random(seed)
    audit = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "seed": seed,
        "selection": {
            "tutorial_sample_size": TUTORIAL_SAMPLE_SIZE,
            "chapter_sample_size_per_tutorial": CHAPTER_SAMPLE_SIZE,
        },
        "tools": {},
        "status": "running",
    }

    try:
        # 分页读取全部教程，保留每次工具调用的原始返回值。
        pages = []
        tutorials = []
        offset = 0
        while True:
            result = await server.list_tutorials(limit=PAGE_SIZE, offset=offset)
            pages.append(result)
            tutorials.extend(result["items"])
            if not result["has_more"]:
                break
            offset += PAGE_SIZE
        audit["tools"]["list_tutorials"] = {
            "status": "passed",
            "calls": pages,
            "unique_tutorial_count": len({item["url"] for item in tutorials}),
        }

        if len(tutorials) < TUTORIAL_SAMPLE_SIZE:
            raise RuntimeError(f"教程数不足 {TUTORIAL_SAMPLE_SIZE}，实际 {len(tutorials)}")

        selected_tutorials = rng.sample(tutorials, TUTORIAL_SAMPLE_SIZE)
        toc_records = []
        content_records = []
        for tutorial in selected_tutorials:
            record = {"tutorial": tutorial}
            try:
                toc = await server.get_tutorial_toc(tutorial_url=tutorial["url"])
                record["toc"] = {"status": "passed", "result": toc}
            except Exception as exc:
                record["toc"] = {"status": "failed", **_error_record(exc)}
                toc_records.append(record)
                continue

            chapters = toc["items"]
            selected_chapters = rng.sample(chapters, min(CHAPTER_SAMPLE_SIZE, len(chapters)))
            record["selected_chapters"] = []
            for chapter in selected_chapters:
                chapter_record = {"chapter": chapter}
                try:
                    # 不传 max_chars/image_mode，验证工具默认值。
                    content = await server.get_tutorial_content(url=chapter["url"])
                    chapter_record["content"] = {"status": "passed", "result": content}
                except Exception as exc:
                    chapter_record["content"] = {"status": "failed", **_error_record(exc)}
                record["selected_chapters"].append(chapter_record)
                content_records.append(chapter_record)
            toc_records.append(record)

        audit["tools"]["get_tutorial_toc"] = {
            "status": "passed" if all(r["toc"]["status"] == "passed" for r in toc_records) else "failed",
            "calls": toc_records,
        }
        audit["tools"]["get_tutorial_content"] = {
            "status": "passed" if content_records and all(r["content"]["status"] == "passed" for r in content_records) else "failed",
            "calls": content_records,
            "default_max_chars": server.SETTINGS.default_max_chars,
        }
        audit["status"] = "passed" if all(t["status"] == "passed" for t in audit["tools"].values()) else "failed"
    except Exception as exc:
        audit["status"] = "failed"
        audit["fatal_error"] = _error_record(exc)
    finally:
        audit["finished_at"] = datetime.now(timezone.utc).isoformat()

    return audit


@pytest.mark.live
@pytest.mark.skipif(
    os.environ.get("RUN_LIVE_TESTS") != "1",
    reason="设置 RUN_LIVE_TESTS=1 才运行真实网站集成审计",
)
def test_live_tool_chain_audit():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    audit = asyncio.run(_run_audit())
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    output = OUTPUT_DIR / f"live-chain-{timestamp}-{audit['seed']}.json"
    output.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"审计结果：{output}")
    assert audit["status"] == "passed", f"联网审计失败，完整结果见：{output}"
