# Bot Framework 기본 개념 정리

이 문서는 Teams 봇 코드에서 자주 등장하는 `ActivityHandler`, `TurnContext`,
`ChannelAccount`, `activity`, `from_property`의 역할을 정리한 문서입니다.

## 전체 구조

Microsoft Bot Framework에서는 Teams에서 발생한 메시지, 멤버 추가, 대화 시작 같은
이벤트를 `Activity`라는 객체로 표현합니다.

봇은 이 `Activity`를 직접 받는 것이 아니라, `TurnContext`라는 실행 문맥 객체를 통해
받습니다. 그리고 `ActivityHandler`를 상속하면 메시지 이벤트, 멤버 추가 이벤트 같은
상황별 메서드를 만들어 처리할 수 있습니다.

간단히 보면 다음 흐름입니다.

```text
Teams 사용자 이벤트
        ↓
Bot Framework가 Activity 생성
        ↓
TurnContext에 Activity를 담아서 봇에 전달
        ↓
ActivityHandler의 상황별 메서드 실행
        ↓
turn_context.send_activity(...)로 응답
```

## ActivityHandler

```python
from botbuilder.core import ActivityHandler
```

`ActivityHandler`는 봇의 기본 이벤트 처리 클래스입니다.

봇 클래스를 만들 때 `ActivityHandler`를 상속하면 Bot Framework가 들어온 이벤트 종류에
따라 적절한 메서드를 호출해줍니다.

예를 들어:

```python
class TeamsNotificationBot(ActivityHandler):
    async def on_message_activity(self, turn_context):
        ...

    async def on_members_added_activity(self, members_added, turn_context):
        ...
```

여기서:

- `on_message_activity`: 사용자가 봇에게 메시지를 보냈을 때 실행됩니다.
- `on_members_added_activity`: 봇이 대화방에 추가되거나 새 멤버가 추가되었을 때 실행됩니다.

즉, `ActivityHandler`는 "어떤 이벤트가 들어왔을 때 어떤 메서드를 실행할지"를 연결해주는
봇 이벤트 처리 뼈대입니다.

## TurnContext

```python
from botbuilder.core import TurnContext
```

`TurnContext`는 현재 한 번의 봇 처리 흐름에 대한 컨텍스트 객체입니다.

Bot Framework에서는 사용자의 메시지 하나, 멤버 추가 이벤트 하나처럼 봇이 한 번 처리하는
단위를 `turn`이라고 생각할 수 있습니다.

그래서 `turn_context`는 "이번에 들어온 이벤트를 처리하는 데 필요한 정보와 응답 기능을
담은 객체"입니다.

대표적으로 다음처럼 사용합니다.

```python
turn_context.activity
```

현재 들어온 메시지나 이벤트 데이터입니다.

```python
await turn_context.send_activity("메시지")
```

Teams 사용자에게 답장을 보냅니다.

```python
TurnContext.get_conversation_reference(turn_context.activity)
```

나중에 봇이 먼저 사용자에게 알림을 보낼 수 있도록 대화 참조 정보를 가져옵니다.

## Activity

```python
turn_context.activity
```

`activity`는 Teams에서 발생한 실제 이벤트 데이터입니다.

사용자가 메시지를 보냈다면 그 메시지 내용, 보낸 사람, 대화방 정보, 채널 정보 등이
`activity` 안에 들어 있습니다.

예를 들어:

```python
turn_context.activity.text
```

사용자가 보낸 메시지 텍스트입니다.

```python
turn_context.activity.from_property
```

메시지나 이벤트를 발생시킨 사용자 정보입니다.

```python
turn_context.activity.recipient
```

메시지를 받은 대상입니다. 봇 입장에서는 보통 봇 자신입니다.

```python
turn_context.activity.conversation
```

대화방 또는 채팅 정보입니다.

```python
turn_context.activity.channel_id
```

이 이벤트가 발생한 채널입니다. Teams라면 보통 `msteams`입니다.

정리하면 `activity`는 "무슨 일이 일어났는지"에 대한 데이터입니다.

## ChannelAccount

```python
from botbuilder.schema import ChannelAccount
```

`ChannelAccount`는 Teams 사용자나 봇 계정 정보를 표현하는 모델 클래스입니다.

예를 들어 아래 코드에서:

```python
user: ChannelAccount = turn_context.activity.from_property
```

`user`는 메시지를 보낸 Teams 사용자입니다.

`ChannelAccount`에는 보통 다음 같은 정보가 들어 있습니다.

```python
user.id
user.name
user.aad_object_id
```

Teams에서는 사용자를 식별하기 위해 Microsoft Entra ID, 예전 Azure AD의 사용자 ID를
사용하는 경우가 많습니다. 이때 `aad_object_id` 같은 값이 중요하게 쓰입니다.

## from_property

```python
turn_context.activity.from_property
```

`from_property`는 이번 `activity`를 발생시킨 사람을 의미합니다.

사용자가 봇에게 메시지를 보냈다면:

```python
user = turn_context.activity.from_property
```

여기서 `user`는 그 메시지를 보낸 Teams 사용자입니다.

이름이 `from`이 아니라 `from_property`인 이유는 Python에서 `from`이 예약어이기
때문입니다.

개념적으로는 다음과 비슷합니다.

```python
activity.from
```

하지만 Python에서는 `from`이라는 이름을 속성으로 직접 쓰기 어렵기 때문에 SDK에서
`from_property`라는 이름을 사용합니다.

## 코드 흐름 예시

아래 코드는 사용자가 봇에게 메시지를 보냈을 때의 흐름입니다.

```python
async def on_message_activity(self, turn_context: TurnContext):
    user: ChannelAccount = turn_context.activity.from_property
    user_id = user.aad_object_id or user.id

    reference = TurnContext.get_conversation_reference(turn_context.activity)
    save_conversation_reference(user_id, reference)

    await turn_context.send_activity(
        "O365 Assistant 봇 연결 완료! 이제 개인 일정 알림을 받을 수 있어요."
    )
```

흐름을 풀어보면 다음과 같습니다.

1. 사용자가 Teams에서 봇에게 메시지를 보냅니다.
2. Bot Framework가 그 메시지를 `Activity`로 만듭니다.
3. 그 `Activity`가 `TurnContext` 안에 담겨 `on_message_activity`로 전달됩니다.
4. `turn_context.activity.from_property`에서 메시지를 보낸 사용자 정보를 꺼냅니다.
5. 사용자 ID를 기준으로 대화 참조 정보를 저장합니다.
6. `turn_context.send_activity(...)`로 사용자에게 답장을 보냅니다.

## 핵심 요약

```python
ActivityHandler
```

봇 이벤트를 처리하는 기본 클래스입니다.

```python
TurnContext
```

현재 들어온 한 번의 요청이나 이벤트를 처리하기 위한 실행 문맥입니다.

```python
Activity
```

Teams에서 발생한 실제 메시지나 이벤트 데이터입니다.

```python
ChannelAccount
```

Teams 사용자나 봇 계정 정보를 담는 객체입니다.

```python
turn_context.activity.from_property
```

이번 메시지나 이벤트를 발생시킨 사용자입니다.

```python
turn_context.send_activity(...)
```

Teams 사용자에게 메시지를 보내는 함수입니다.
