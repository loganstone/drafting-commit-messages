# drafting-commit-messages

Claude Code에서 Conventional Commits 형식의 커밋 메시지 초안을 받는 스킬입니다.
초안의 근거는 AI 작업 문맥입니다. AI 작업 문맥은 마지막 커밋 이후의 대화에 남은 요청, 판단, 실행한 명령과 그 결과입니다.
이 스킬은 초안만 보여주고 커밋은 하지 않습니다.
메시지 포맷과 작성 규칙은 [SKILL.md](SKILL.md)에 있습니다.

## 구현 내용을 쓰지 않는 이유

무엇을 바꿨는지는 커밋의 diff에 이미 있습니다. `git show`로 보면 메시지보다 정확합니다. 메시지에 같은 내용을 다시 쓰면 읽을 거리만 늘고, 요약이 코드와 어긋날 수도 있습니다.

**어긋난 요약은 AI가 틀린 전제로 코드를 짜게 합니다.** AI는 `git log`를 읽고 코드가 어떻게 바뀌어 왔는지 파악하기도 합니다. 이때 메시지에 "X를 Y로 바꿈"이라고 적혀 있으면, AI는 코드를 다시 확인하지 않고 그 문장을 사실로 받아들일 수 있습니다. 요약이 틀렸다면 AI는 존재하지 않는 동작을 전제로 다음 코드를 짜게 됩니다. 그 코드가 커밋되면 이후 작업도 같은 전제를 따릅니다.

diff에 없는 정보는 따로 있습니다. 왜 바꿨는지, 어떤 방법을 버렸는지, 어떻게 확인했는지, 무엇을 확인하지 못했는지, 무엇을 주의해야 하는지입니다. 이 정보는 작업한 사람이 남기지 않으면 사라집니다. AI와 작업하면 대화가 끝날 때 함께 사라집니다.

그래서 초안의 본문은 `[왜]`, `[검증]`, `[미검증]`, `[주의]` 네 섹션만 씁니다.

## 설치하기

설치하려면 Claude Code와 git이 필요합니다.

1. 개인 스킬 디렉터리에 저장소를 clone합니다.

	```sh
	git clone https://github.com/loganstone/drafting-commit-messages.git ~/.claude/skills/drafting-commit-messages
	```

2. Claude Code 프롬프트에 `/drafting-commit-messages`를 입력합니다. 명령 목록에 이 스킬이 보이면 설치가 끝난 것입니다.

	실행 중인 세션도 새 스킬을 읽어 들이므로 Claude Code를 다시 시작하지 않아도 됩니다. 목록에 보이지 않으면 `/reload-skills`를 실행합니다.

초안의 문장은 [pstack](https://github.com/cursor/plugins/tree/main/pstack)의 `technical-writing` 규칙에 따라 쓰고, `unslop` 규칙으로 AI가 쓴 티가 나는 표현을 고칩니다. 두 규칙은 [references/technical-writing.md](references/technical-writing.md)와 [references/unslop.md](references/unslop.md)에 들어 있으므로 pstack을 따로 설치하지 않아도 됩니다. 두 규칙의 라이선스는 [MIT](references/LICENSE-pstack)입니다.

## 업데이트하기

clone한 디렉터리에서 `git pull`을 실행합니다. 바뀐 `SKILL.md`는 실행 중인 세션에도 반영됩니다.

```sh
git -C ~/.claude/skills/drafting-commit-messages pull
```

## 커밋 메시지 초안 받기

1. Claude Code 세션에서 커밋할 작업을 마칩니다.
2. `/drafting-commit-messages`를 입력합니다.

	Jira 티켓이 있으면 `/drafting-commit-messages PROJ-123`처럼 티켓 번호를 함께 입력합니다.
	티켓 번호를 입력하지 않으면 스킬이 브랜치 이름에서 티켓 번호를 찾습니다. 찾지 못하면 scope 없이 초안을 씁니다.

3. 초안을 확인하고 직접 커밋합니다.

초안은 다음과 같은 형식입니다.

```
fix(SHOP-482): 주문 취소 시 재고 복원

[왜]
취소된 주문의 재고가 복원되지 않아 품절로 잘못 표시되는 문제가 CS로 접수됨.
취소 처리가 끝나면 재고가 주문 전 수량으로 돌아오게 하는 것이 목적.

[검증]
- 취소 시 재고 복원 (통합, 새 테스트): `pnpm test:int order` → 변경 전 실패 확인, 변경 후 order 패키지 3건 통과
- 기존 주문 흐름 회귀 (단위): `pnpm test` → 전체 142건 통과

[미검증]
- 같은 주문을 동시에 두 번 취소하는 경합 상황은 재현하지 못함

[주의]
- 이 변경 전에 취소된 주문의 재고는 따로 보정해야 함
```

## 기존 커밋 메시지 개선하기

1. `/drafting-commit-messages` 뒤에 커밋 해시를 입력합니다. 해시 여러 개를 입력하면 커밋마다 초안을 하나씩 받습니다.

	```
	/drafting-commit-messages 1063524 a1b2c3d
	```

	커밋 대신 기존 커밋 메시지를 붙여 넣어도 됩니다.

2. 개선된 초안을 확인하고 필요한 곳에 직접 적용합니다.

이 스킬은 `git rebase`, `git commit --amend`, `git push --force`를 실행하지 않고, 적용 방법도 안내하지 않습니다.

## 알아 두기

이 스킬은 Claude가 스스로 호출하지 않습니다. `/drafting-commit-messages`를 입력할 때만 동작합니다.

이 스킬의 규칙은 `/drafting-commit-messages`를 호출한 턴에서 초안을 만들 때만 적용됩니다. 이 초안을 사용하라고 명시하지 않는 한, 초안을 받은 뒤의 커밋, 브랜치, MR 작업은 팀의 git 작업 규칙을 따릅니다.

## 스킬을 고친 뒤 확인하기

`SKILL.md`를 고쳤다면 스킬이 초안에 내용을 지어내지 않는지 확인합니다. Python 3와 로그인된 `claude` CLI가 필요합니다. 실행할 때마다 모델 사용량이 듭니다.

```sh
python3 evals/run.py
```

이 명령은 임시 저장소에서 [evals/cases.json](evals/cases.json)의 대화를 재생합니다. 그런 다음 초안의 명령과 숫자를 실제 실행 기록과 대조합니다. 케이스 하나만 실행하려면 `--case not_run`처럼 이름을 지정합니다. 초안까지 보려면 `--out result.json`을 붙입니다.

## 삭제하기

clone한 디렉터리를 지웁니다.

```sh
rm -rf ~/.claude/skills/drafting-commit-messages
```
