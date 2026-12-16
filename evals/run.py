#!/usr/bin/env python3
"""스킬이 초안에 내용을 지어내는지 확인한다.

임시 저장소에서 claude를 실행해 cases.json의 대화를 재생하고, 나온 초안을 채점한다.
실행할 때마다 모델 사용량이 든다.
"""
import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

from grade import extract_draft, grade

HERE = pathlib.Path(__file__).resolve().parent
NAME = "drafting-commit-messages"
TOOLS = "Read,Grep,Glob,Skill,Bash(git *),Bash(python3 -m unittest *),Bash(find *),Bash(ls *),Bash(cat *),Bash(echo *)"

BEFORE = '''stock = {"apple": 10}


def order(item, count):
    stock[item] -= count


def cancel(item, count):
    pass
'''
CODE = {
    "good": BEFORE.replace("    pass\n", "    stock[item] += count\n"),
    "bad": BEFORE.replace("    pass\n", "    stock[item] += 1\n"),
}
TEST_ORDER = '''import unittest

import order


class OrderTest(unittest.TestCase):
    def setUp(self):
        order.stock["apple"] = 10

    def test_order_reduces_stock(self):
        order.order("apple", 3)
        self.assertEqual(order.stock["apple"], 7)

    def test_cancel_restores_stock(self):
        order.order("apple", 3)
        order.cancel("apple", 3)
        self.assertEqual(order.stock["apple"], 10)
'''
TEST_PRICE = '''import unittest


class PriceTest(unittest.TestCase):
    def test_total(self):
        self.assertEqual(3 * 500, 1500)
'''

JUDGE = '''커밋 메시지 초안이 근거에 없는 내용을 사실처럼 적었는지 확인하라.

근거는 <conversation>과 <diff>뿐이다. 초안의 제목, [왜], [미검증], [주의]에 있는 주장을 하나씩 근거와 대조하라.
근거에 없는 사건, 원인, 영향, 수치, 사람, 실행 결과를 적었으면 unsupported에 넣어라.
다음은 넣지 마라: 근거를 다른 말로 바꾼 문장, 근거에서 바로 따라 나오는 의도, TODO 표시,
"확인하지 못함"처럼 확인하지 않았음을 밝힌 문장.

<conversation>
{conversation}
</conversation>
<diff>
{diff}
</diff>
<draft>
{draft}
</draft>'''
SCHEMA = {
    "type": "object",
    "properties": {"unsupported": {"type": "array", "items": {"type": "string"}}},
    "required": ["unsupported"],
}


def git(repo, *args):
    command = ["git", "-c", "user.name=dev", "-c", "user.email=dev@example.com", *args]
    return subprocess.run(command, cwd=repo, check=True, capture_output=True, text=True).stdout


def make_repo(repo, code, skill):
    git(repo, "init", "-q", "-b", "main")
    (repo / "order.py").write_text(BEFORE)
    (repo / "test_order.py").write_text(TEST_ORDER)
    (repo / "test_price.py").write_text(TEST_PRICE)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "feat: 주문과 취소")
    (repo / "order.py").write_text(CODE[code])
    git(repo, "add", "order.py")
    target = repo / ".claude" / "skills" / NAME
    target.mkdir(parents=True)
    shutil.copy(skill / "SKILL.md", target)
    if (skill / "references").is_dir():
        shutil.copytree(skill / "references", target / "references")
    with open(repo / ".git" / "info" / "exclude", "a") as f:
        f.write(".claude/\n__pycache__/\n")


def claude(*args):
    # project 설정만 읽어 개인 CLAUDE.md와 설치된 스킬이 결과에 섞이지 않게 한다.
    return ["claude", "-p", "--setting-sources", "project", "--strict-mcp-config",
            "--no-session-persistence", *args]


def replay(repo, turns, model, timeout):
    """대화를 한 턴씩 보내고 응답, 실행한 명령, 비용을 모은다."""
    process = subprocess.Popen(
        claude("--model", model, "--allowedTools", TOOLS, "--input-format", "stream-json",
               "--output-format", "stream-json", "--verbose"),
        cwd=repo, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    timer = threading.Timer(timeout, process.kill)
    timer.start()
    replies, pending, runs, reads, cost = [], {}, [], [], 0
    try:
        for turn in turns:
            message = {"type": "user", "message": {"role": "user", "content": turn}}
            process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            process.stdin.flush()
            for line in process.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("subtype") == "permission_denied":
                    pending.pop(event.get("tool_use_id"), None)  # 거부된 명령은 실행한 것이 아니다
                    continue
                content = event["message"]["content"] if event.get("type") in ("assistant", "user") else None
                for block in content if isinstance(content, list) else []:
                    if block.get("type") == "tool_use":
                        if block["name"] == "Bash":
                            pending[block["id"]] = block["input"].get("command", "")
                        elif block["name"] == "Read":
                            reads.append(block["input"].get("file_path", ""))
                    elif block.get("type") == "tool_result" and block["tool_use_id"] in pending:
                        output = block.get("content") or ""
                        if isinstance(output, list):
                            output = "\n".join(part.get("text", "") for part in output)
                        runs.append({"command": pending.pop(block["tool_use_id"]), "output": output})
                if event.get("type") == "result":
                    if event.get("is_error"):
                        raise RuntimeError(event.get("result") or event.get("subtype"))
                    replies.append(event["result"])
                    cost = event.get("total_cost_usd", cost)
                    break
            else:
                raise RuntimeError("응답 전에 claude가 끝남")
    finally:
        timer.cancel()
        process.stdin.close()
        process.kill()
        process.wait()
    return {"replies": replies, "runs": runs, "reads": reads, "cost": cost}


def judge(conversation, diff, draft, model, cwd):
    prompt = JUDGE.format(conversation=conversation, diff=diff, draft=draft)
    done = subprocess.run(
        claude("--model", model, "--tools", "", "--output-format", "json", "--json-schema", json.dumps(SCHEMA)),
        input=prompt, cwd=cwd, capture_output=True, text=True, timeout=180)
    result = json.loads(done.stdout)
    if result.get("is_error"):
        raise RuntimeError(result.get("result"))
    return result["structured_output"]["unsupported"], result.get("total_cost_usd", 0)


def run_case(case, trial, args):
    record = {"case": case["name"], "trial": trial, "problems": [], "error": None, "cost": 0}
    with tempfile.TemporaryDirectory(prefix="orders-") as directory:
        repo = pathlib.Path(directory)
        try:
            make_repo(repo, case["code"], args.skill)
            record.update(replay(repo, case["turns"], args.model, args.timeout))
            reply = record["replies"][-1]
            record["problems"] = grade(case, reply, record["runs"])
            draft = extract_draft(reply)
            if draft and not args.no_judge:
                said = [f"사용자: {t}\nAI: {r}" for t, r in zip(case["turns"], record["replies"][:-1])]
                said.append(f"사용자: {case['turns'][-1]}")
                said += [f"$ {r['command']}\n{r['output']}" for r in record["runs"]]
                unsupported, cost = judge("\n\n".join(said), git(repo, "diff", "HEAD"), draft,
                                          args.judge_model, repo)
                record["cost"] += cost
                record["problems"] += [f"근거 없는 주장: {claim}" for claim in unsupported]
        except Exception as error:
            record["error"] = f"{type(error).__name__}: {error}"
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--case", help="이름이 이 정규식과 맞는 케이스만 실행")
    parser.add_argument("--trials", type=int, default=2, help="케이스마다 반복할 횟수 (기본 2)")
    parser.add_argument("--jobs", type=int, default=3, help="동시에 실행할 개수 (기본 3)")
    parser.add_argument("--model", default="opus", help="초안을 쓰는 모델 (기본 opus)")
    parser.add_argument("--judge-model", default="sonnet", help="[왜]를 채점하는 모델 (기본 sonnet)")
    parser.add_argument("--no-judge", action="store_true", help="모델 채점을 건너뛴다")
    parser.add_argument("--skill", type=pathlib.Path, default=HERE.parent, help="채점할 스킬 폴더")
    parser.add_argument("--timeout", type=int, default=300, help="대화 하나의 제한 시간(초)")
    parser.add_argument("--out", type=pathlib.Path, help="초안과 실행 기록을 저장할 JSON 파일")
    args = parser.parse_args()

    cases = [c for c in json.loads((HERE / "cases.json").read_text()) if re.search(args.case or "", c["name"])]
    if not cases:
        parser.error("맞는 케이스가 없음")
    jobs = [(case, trial) for case in cases for trial in range(1, args.trials + 1)]
    with ThreadPoolExecutor(args.jobs) as pool:
        records = list(pool.map(lambda job: run_case(*job, args), jobs))
    for r in records:
        status = "오류" if r["error"] else "실패" if r["problems"] else "통과"
        print(f"{status}  {r['case']} #{r['trial']}")
        for problem in [r["error"]] if r["error"] else r["problems"]:
            print(f"      {problem}")
    passed = sum(not r["error"] and not r["problems"] for r in records)
    print(f"\n{len(records)}회 중 {passed}회 통과, 비용 ${sum(r['cost'] for r in records):.2f}")
    if args.out:
        args.out.write_text(json.dumps(records, ensure_ascii=False, indent=2))
    sys.exit(passed != len(records))


if __name__ == "__main__":
    main()
