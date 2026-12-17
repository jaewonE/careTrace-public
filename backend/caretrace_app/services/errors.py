"""서비스가 내는 업무 오류. API가 HTTP 상태로 바꾼다(main.py의 예외 처리기).

메시지는 화면에 그대로 보이므로 한국어 한 문장으로 쓴다.
"""


class AppError(Exception):
    status = 400

    def __init__(self, message: str, **detail):
        super().__init__(message)
        self.message = message
        self.detail = detail


class NotFound(AppError):
    """없는 아이·텀·문서·요소."""
    status = 404


class Invalid(AppError):
    """입력 값이 규칙에 맞지 않음(날짜 형식, 파일 종류 등)."""
    status = 422


class Conflict(AppError):
    """지금 상태와 맞지 않음: 다른 곳에서 먼저 고침(base_hash 불일치), 이름 중복, 기록이 있어 지울 수 없음 등."""
    status = 409


class ReadOnly(AppError):
    """끝난 텀처럼 고칠 수 없는 것을 고치려 함."""
    status = 403
