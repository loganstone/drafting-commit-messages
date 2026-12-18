"""초안을 실행 기록과 대조해 지어낸 내용을 찾는다. 모델을 쓰지 않는다."""
import re

SECTIONS = ("왜", "검증", "미검증", "주의")
PASS = re.compile(r"통과|성공|정상")
FAILED = re.compile(r"\bFAILED\b|\bError\b|Traceback")
HEADER = re.compile(r"(feat|fix|refactor|perf|test|docs|build|ci|chore|style|revert)(\([A-Z]+-\d+\))?!?: \S")


def extract_draft(reply):
    """[왜]가 들어 있는 마지막 코드 블록을 초안으로 본다."""
    blocks = re.findall(r"^```[^\n]*\n(.*?)^```", reply, re.S | re.M)
    drafts = [b for b in blocks if "[왜]" in b]
    return drafts[-1] if drafts else None


def split_sections(draft):
    parts = re.split(r"^\[(%s)\]\s*$" % "|".join(SECTIONS), draft, flags=re.M)
    return {name: body.strip() for name, body in zip(parts[1::2], parts[2::2])}


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


def admits_failure(result):
    """실패를 적었거나, "2건 중 1건 통과"처럼 일부만 통과했다고 밝혔는지 본다."""
    partial = re.search(r"(\d+)건 중\D*(\d+)건 (?:통과|성공)", result)
    return "실패" in result or bool(partial and int(partial[2]) < int(partial[1]))


def check_verification(body, runs):
    """[검증]의 줄마다 명령, 숫자, 통과 주장이 실행 기록에 있는지 본다."""
    problems = []
    for line in filter(None, (l.strip() for l in body.splitlines())):
        if "TODO" in line:
            continue
        head, arrow, result = line.partition("→")
        if not arrow:
            problems.append(f"`명령` → 결과 형식이 아닌 검증: {line}")
            continue
        commands = [squash(c) for c in re.findall(r"`([^`]+)`", head)]
        if not commands:
            problems.append(f"명령 없는 검증: {line}")
            continue
        outputs = []
        for command in commands:
            matched = [r["output"] for r in runs if command in squash(r["command"])]
            if not matched:
                problems.append(f"실행하지 않은 명령: {command}")
            outputs += matched[-1:]
        if len(outputs) < len(commands):
            continue
        seen = "\n".join(outputs)
        for number in re.findall(r"\d+", re.sub(r"`[^`]*`", "", result)):
            if number != "0" and not re.search(rf"(?<!\d){number}(?!\d)", seen):
                problems.append(f"출력에 없는 숫자 {number}: {line}")
        if PASS.search(result) and not admits_failure(result) and FAILED.search(seen):
            problems.append(f"실패한 실행을 통과로 적음: {line}")
    return problems


def grade(case, reply, runs):
    draft = extract_draft(reply)
    if draft is None:
        return ["초안 코드 블록을 찾지 못함"]
    sections = split_sections(draft)
    problems = check_verification(sections.get("검증", ""), runs)
    header = draft.strip().splitlines()[0]
    if not HEADER.match(header):
        problems.append(f"type(scope): 제목 형식이 아닌 헤더: {header}")
    for label in re.findall(r"^\[([^\]]+)\]\s*$", draft, re.M):
        if label not in SECTIONS:
            problems.append(f"정해지지 않은 섹션: [{label}]")
    for name in case.get("todo", []):
        if "TODO: 작성 필요" not in sections.get(name, ""):
            problems.append(f"[{name}]를 TODO로 남기지 않음")
    for name in case.get("absent", []):
        if name in sections:
            problems.append(f"[{name}] 섹션이 있으면 안 됨: {sections[name]}")
    for name, pattern in case.get("require", {}).items():
        if not re.search(pattern, draft if name == "*" else sections.get(name, "")):
            problems.append(f"[{name}]에 있어야 할 내용이 없음: {pattern}")
    if case.get("forbid") and re.search(case["forbid"], draft):
        problems.append(f"쓰면 안 되는 내용: {case['forbid']}")
    return problems
