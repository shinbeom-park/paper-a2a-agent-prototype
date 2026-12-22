# 논문 근거 A2A 에이전트 프로토타입

학생이 쓰는 외부 AI(ChatGPT, Claude 같은 범용 AI) 안에서 논문 근거를 바로 받아 보는 구조를 직접 만들어 본 개인 프로토타입입니다. 논문 플랫폼의 학생 구독 구조를 뜯어 보고 다른 구조를 제안하는 역기획에서 출발했습니다. 지금은 공개 논문 DB인 OpenAlex로 동작합니다.

<img src="docs/demo.png" width="560" alt="시연 화면: &quot;소상공인 AI 도입 장벽 근거 찾아줘&quot; 질문에 논문 에이전트가 근거 답과 출처를 돌려주는 모습">

## 1. 왜 만들었나

- 지금 구조(이렇게 본다): 학교가 논문 플랫폼을 구독하고, 학생은 학교 계정으로 플랫폼 사이트에 들어가 직접 검색하고 원문을 연다.
- 가설: 학생이 자료 찾기를 외부 AI에서 시작하는 경우가 늘면, 학교가 낸 구독이 학생의 실제 검색 흐름 밖에 남을 수 있다.
- 제안: 외부 AI가 질문을 논문 플랫폼의 에이전트에 넘기고, 에이전트는 답, `[번호]` 인용, 출처 링크만 돌려준다. 원문은 플랫폼에 남고, 학생은 출처 링크를 눌러 학교 계정으로 원문을 연다.

이 프로토타입이 확인한 것은 제안 가운데 "질문을 넘기고 답·인용·출처만 돌려받는" 연결 구조입니다. 학교 계정 연동은 제안 단계이며 만들지 않았습니다. 지금 구조와 가설은 실제 학생이나 학교에 확인하지 않았습니다.

## 2. 구조

```mermaid
flowchart TD
    U["외부 AI<br/>예: ChatGPT Edu"] -->|"MCP"| M
    W["시연용 웹 화면<br/>web_demo.py"] -->|"MCP"| M
    M["MCP 서버<br/>mcp_server.py"] -->|"A2A"| S["A2A 서버<br/>a2a_server.py"]
    S -->|"질문 전달"| R["리서치 에이전트<br/>research_agent.py"]
    R -->|"검색"| D["데이터 소스<br/>sources.py<br/>지금은 OpenAlex"]
    D -->|"서지정보 · 초록"| R
```

- MCP: AI 앱에 외부 도구를 붙이는 표준 연결 방식
- A2A: AI 에이전트끼리 일을 맡기고 결과를 받는 표준 방식

### 질문 하나가 처리되는 순서

1. 외부 AI나 웹 화면이 MCP 도구 `paper_research` 계열을 불러 질문을 넘긴다.
2. MCP 서버가 A2A로 논문 에이전트에 일을 맡긴다.
3. 에이전트가 질문을 짧은 검색어 여러 개로 나누어 논문 DB를 검색한다.
4. 제목과 초록을 보고 관련도를 매겨 무관한 논문을 버린다. 남은 논문이 2편보다 적으면 더 넓은 검색어로 한 번 더 찾는다.
5. 고른 논문을 최대 3편까지 근거로 답을 쓰고 `[번호]` 인용을 붙인다.

### 돌려주는 것과 돌려주지 않는 것

| 돌려주는 것 | 돌려주지 않는 것 |
| --- | --- |
| 답, `[번호]` 인용, 출처(서지정보와 링크) | 논문 원문, 초록 원문 |

에이전트도 서지정보와 초록까지만 읽고, 논문 본문은 읽지 않습니다.

### 파일

| 파일 | 역할 |
| --- | --- |
| `mcp_server.py` | 외부 AI가 붙는 입구. 도구 `paper_research`(글로 답), `paper_research_detail`(웹 화면용 구조화 결과) |
| `a2a_server.py` | a2a-sdk로 만든 A2A 서버. 에이전트 카드를 `/.well-known/agent-card.json`에 공개 |
| `research_agent.py` | 에이전트 본체. 검색어 생성, 관련도 재정렬, 근거 답 작성(Claude API) |
| `sources.py` | 논문 DB 어댑터. `PAPER_SOURCE` 값으로 데이터 소스 교체(`openalex` 기본, `kci`, `mock`). 새 소스는 같은 모양의 어댑터 하나를 더하면 됨 |
| `papers.py` | 모든 소스가 공통으로 쓰는 논문 모양(`Paper`)과 가짜 데이터 |
| `web_demo.py`, `web/` | 시연용 대화창 웹 화면 |
| `demo.py` | 터미널에서 한 번에 돌려 보는 시연 |
| `fixtures/` | OpenAlex 실제 검색 결과(서지정보만) 녹화본. 인터넷 없이 시험할 때 사용 |

## 3. 실행하기

처음 해 보는 분도 따라 할 수 있게 순서대로 적었습니다. 아래에서 내 컴퓨터에 맞는 쪽을 눌러 펼치면, 설치부터 켜고 끄기까지 그 안에서 끝납니다.

### Claude API 키 받기 (선택)

키가 없어도 화면은 켜집니다. 이때 답만 규칙 기반 예시로 나옵니다. Claude가 쓴 답을 보려면 키를 넣습니다.

1. [Claude Console](https://platform.claude.com/)에 가입하거나 로그인합니다.
2. [API keys](https://platform.claude.com/keys/api-keys) 페이지에서 Create key를 누르고, 키 이름을 정해 만듭니다.
3. 키는 만든 화면에서 한 번만 보이니 바로 복사해 둡니다.
4. API는 쓴 만큼 요금이 나오며, 미리 충전한 크레딧에서 빠집니다. Console의 Billing 페이지에서 Buy credits로 충전합니다. Claude 앱 유료 구독과는 따로 계산됩니다.

키는 `.env` 파일의 `ANTHROPIC_API_KEY=` 줄에 `=` 바로 뒤로, 따옴표나 띄어쓰기 없이 넣습니다. 아래는 모양만 보여 주는 가짜 값입니다.

```
ANTHROPIC_API_KEY=sk-ant-여기에-복사한-키-붙여넣기
```

`.env`는 GitHub에 올라가지 않으니 키가 공개되지 않습니다. 이 파일은 다른 사람에게 보내지 마세요.

<details>
<summary>맥에서 실행하기</summary>

#### 1) 준비물

- Python 3.12: [python.org](https://www.python.org/downloads/)에서 설치합니다.
- Git: [git-scm.com](https://git-scm.com/downloads)에서 설치합니다.
- 터미널: Spotlight(Command + Space)에서 "터미널"을 검색해 엽니다.

#### 2) 내려받고 설치하기

아래 묶음을 통째로 복사해 터미널에 붙여 넣고 Enter를 누릅니다. 설치에 몇 분 걸릴 수 있습니다.

```bash
git clone https://github.com/shinbeom-park/paper-a2a-agent-prototype.git
cd paper-a2a-agent-prototype
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

끝나면 터미널 줄 앞에 `(.venv)`가 보입니다.

#### 3) 키 넣기 (선택)

아래 명령으로 `.env`를 텍스트 편집기로 엽니다. 위 예시처럼 키를 넣고 저장합니다.

```bash
open -e .env
```

#### 4) 켜고 끄기

같은 터미널에서 실행합니다.

```bash
python web_demo.py
```

잠시 뒤 브라우저에 http://127.0.0.1:8000 이 열립니다. 열리지 않으면 이 주소를 주소창에 직접 넣습니다. 대화창에 질문을 쓰면 답과 출처가 나옵니다.

끌 때는 터미널에서 Ctrl + C를 누릅니다. Command가 아니라 Ctrl입니다.

#### 5) 다음에 다시 켜기

새 터미널에서 아래 묶음을 실행합니다.

```bash
cd paper-a2a-agent-prototype
source .venv/bin/activate
python web_demo.py
```

</details>

<details>
<summary>윈도우에서 실행하기</summary>

#### 1) 준비물

- Python 3.12: [python.org](https://www.python.org/downloads/)에서 설치합니다. 설치 첫 화면에서 PATH에 추가하는 칸(Add Python to PATH)을 체크합니다.
- Git: [git-scm.com](https://git-scm.com/downloads)에서 설치합니다.
- 터미널: 시작 메뉴에서 "PowerShell"을 검색해 엽니다.

#### 2) 내려받고 설치하기

아래 묶음을 통째로 복사해 PowerShell에 붙여 넣고 Enter를 누릅니다. 설치에 몇 분 걸릴 수 있습니다.

```powershell
git clone https://github.com/shinbeom-park/paper-a2a-agent-prototype.git
cd paper-a2a-agent-prototype
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

끝나면 줄 앞에 `(.venv)`가 보입니다. `Activate.ps1`을 실행할 수 없다는 빨간 글씨가 나오면 아래 명령을 한 번 실행한 뒤, 위 묶음의 `.venv\Scripts\Activate.ps1`부터 다시 합니다.

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

#### 3) 키 넣기 (선택)

아래 명령으로 `.env`를 메모장으로 엽니다. 위 예시처럼 키를 넣고 저장합니다.

```powershell
notepad .env
```

#### 4) 켜고 끄기

같은 PowerShell에서 실행합니다.

```powershell
python web_demo.py
```

잠시 뒤 브라우저에 http://127.0.0.1:8000 이 열립니다. 열리지 않으면 이 주소를 주소창에 직접 넣습니다. 대화창에 질문을 쓰면 답과 출처가 나옵니다.

끌 때는 PowerShell에서 Ctrl + C를 누릅니다.

#### 5) 다음에 다시 켜기

새 PowerShell에서 아래 묶음을 실행합니다.

```powershell
cd paper-a2a-agent-prototype
.venv\Scripts\Activate.ps1
python web_demo.py
```

</details>

### 터미널에서만 돌려 보기

설치를 마친 터미널에서 웹 화면 없이 이렇게 실행합니다.

```bash
python demo.py "소상공인 AI 도입 장벽 근거 찾아줘"
```

### Claude Code에 붙이기

Claude Code에 직접 붙이려면 `python a2a_server.py`를 먼저 띄운 뒤 다른 터미널에서 실행합니다.

```bash
claude mcp add --transport stdio paper-research -- "$(pwd)/.venv/bin/python" "$(pwd)/mcp_server.py"
```

## 4. 만들면서 고친 것

- 에이전트 답을 기다리다 끊김: MCP 서버의 대기 시간을 180초로 늘림
- 질문과 동떨어진 논문이 잡힘: 제목·초록에서만 찾고, 질문을 검색어 여러 개로 나눈 뒤, Claude가 관련도로 다시 골라 무관한 논문을 버림
- 긴 검색어로 결과 0편: 검색어를 2~3단어로 줄이고, 결과가 적으면 더 넓은 검색어로 한 번 더 찾음

## 5. 확인한 것과 한계

확인한 것
- 질문이 MCP와 A2A를 거쳐 에이전트로 가고, 답·인용·출처만 돌아오는 흐름이 로컬에서 동작함
- "소상공인 디지털 전환", "소상공인 AI 도입 장벽" 두 질문에 관련 논문 3편씩과 DOI로 답함

한계
- OpenAlex는 한국어 논문이 적고 초록이 빠진 경우가 많음. 한국어 근거가 충분하려면 국내 논문 플랫폼이나 KCI(한국학술지인용색인)를 데이터 소스로 붙여야 함
- OpenAlex 말고 다른 데이터 소스 어댑터는 실제 키로 아직 시험하지 않음
- 학교 계정 연동, 로그인, 사용량 제한은 만들지 않았고 로컬에서만 동작함. ChatGPT나 claude.ai에 붙이려면 HTTPS 공개 주소가 필요하며, ChatGPT에서는 시험하지 않음
