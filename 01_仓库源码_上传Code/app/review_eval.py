"""Score a fixed set of labelled teaching patches, including clean negatives."""
import json
from pathlib import Path

from app.review_engine import parse_patch, review_changes
from app.verification import ROOT


def evaluate(dataset=None, cancel=None):
    dataset = Path(dataset) if dataset else ROOT / "tests" / "fixtures" / "review_cases.json"
    cases = json.loads(dataset.read_text(encoding="utf-8"))
    results = []
    total = hits = false_positives = 0
    comments = []
    for case in cases:
        report = review_changes(parse_patch(case["patch"]), cancel=cancel)
        matched = set()
        bugs = []
        for bug in case["expected"]:
            candidates = [(i, f) for i, f in enumerate(report["findings"]) if i not in matched
                          and f["rule"] == bug["rule"] and f["file"] == bug["file"] and f["line"] == bug["line"]]
            found = bool(candidates)
            if found:
                matched.add(candidates[0][0])
            bugs.append(dict(bug, hit=found))
            total += 1
            hits += found
        extra = [f for i, f in enumerate(report["findings"]) if i not in matched]
        false_positives += len(extra)
        results.append({"id": case["id"], "bugs": bugs, "false_positives": extra,
                        "verdict": report["verdict"], "findings": report["findings"],
                        "coverage": report["coverage"]})
        comments.append(f"{case['id']}：{report['verdict']}，{len(report['findings'])} 条")
    recall = hits / total if total else 0
    return {"schema_version": "1.5", "dataset": dataset.name,
            "dataset_type": "固定教学补丁，含已知缺陷与干净对照；非真实团队历史 PR",
            "engine": "offline-static-specialists", "cases": results, "known_bugs": total,
            "hits": hits, "recall": round(recall, 4), "false_positives": false_positives,
            "precision": round(hits / (hits + false_positives), 4) if hits + false_positives else 0,
            "summary_comment": f"评审考卷：命中 {hits}/{total}，召回 {recall:.0%}，误报 {false_positives} 条。\n" + "\n".join(comments),
            "passed": total > 0 and recall >= 0.6 and false_positives <= 3 and not any(r["coverage"]["skipped"] for r in results)}
