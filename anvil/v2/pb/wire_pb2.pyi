from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class FaultReason(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    FAULT_UNSPECIFIED: _ClassVar[FaultReason]
    SERVER_DECLINE: _ClassVar[FaultReason]
    MODEL_ERROR: _ClassVar[FaultReason]
    UNFIT: _ClassVar[FaultReason]
    TRIVIAL_ASK: _ClassVar[FaultReason]
    RECORD: _ClassVar[FaultReason]
    MEMORY: _ClassVar[FaultReason]
FAULT_UNSPECIFIED: FaultReason
SERVER_DECLINE: FaultReason
MODEL_ERROR: FaultReason
UNFIT: FaultReason
TRIVIAL_ASK: FaultReason
RECORD: FaultReason
MEMORY: FaultReason

class WorkerMsg(_message.Message):
    __slots__ = ("hello", "game_open", "ask", "game_close", "ping", "eval")
    HELLO_FIELD_NUMBER: _ClassVar[int]
    GAME_OPEN_FIELD_NUMBER: _ClassVar[int]
    ASK_FIELD_NUMBER: _ClassVar[int]
    GAME_CLOSE_FIELD_NUMBER: _ClassVar[int]
    PING_FIELD_NUMBER: _ClassVar[int]
    EVAL_FIELD_NUMBER: _ClassVar[int]
    hello: WorkerHello
    game_open: GameOpen
    ask: Ask
    game_close: GameClose
    ping: Ping
    eval: Eval
    def __init__(self, hello: _Optional[_Union[WorkerHello, _Mapping]] = ..., game_open: _Optional[_Union[GameOpen, _Mapping]] = ..., ask: _Optional[_Union[Ask, _Mapping]] = ..., game_close: _Optional[_Union[GameClose, _Mapping]] = ..., ping: _Optional[_Union[Ping, _Mapping]] = ..., eval: _Optional[_Union[Eval, _Mapping]] = ...) -> None: ...

class ServerMsg(_message.Message):
    __slots__ = ("hello", "answer", "drain", "ping", "eval_reply", "closed")
    HELLO_FIELD_NUMBER: _ClassVar[int]
    ANSWER_FIELD_NUMBER: _ClassVar[int]
    DRAIN_FIELD_NUMBER: _ClassVar[int]
    PING_FIELD_NUMBER: _ClassVar[int]
    EVAL_REPLY_FIELD_NUMBER: _ClassVar[int]
    CLOSED_FIELD_NUMBER: _ClassVar[int]
    hello: ServerHello
    answer: Answer
    drain: Drain
    ping: Ping
    eval_reply: EvalReply
    closed: Closed
    def __init__(self, hello: _Optional[_Union[ServerHello, _Mapping]] = ..., answer: _Optional[_Union[Answer, _Mapping]] = ..., drain: _Optional[_Union[Drain, _Mapping]] = ..., ping: _Optional[_Union[Ping, _Mapping]] = ..., eval_reply: _Optional[_Union[EvalReply, _Mapping]] = ..., closed: _Optional[_Union[Closed, _Mapping]] = ...) -> None: ...

class WorkerHello(_message.Message):
    __slots__ = ("interface_version", "store_schema", "worker_id", "fork_commit", "catalogue_sha256")
    INTERFACE_VERSION_FIELD_NUMBER: _ClassVar[int]
    STORE_SCHEMA_FIELD_NUMBER: _ClassVar[int]
    WORKER_ID_FIELD_NUMBER: _ClassVar[int]
    FORK_COMMIT_FIELD_NUMBER: _ClassVar[int]
    CATALOGUE_SHA256_FIELD_NUMBER: _ClassVar[int]
    interface_version: int
    store_schema: int
    worker_id: str
    fork_commit: str
    catalogue_sha256: str
    def __init__(self, interface_version: _Optional[int] = ..., store_schema: _Optional[int] = ..., worker_id: _Optional[str] = ..., fork_commit: _Optional[str] = ..., catalogue_sha256: _Optional[str] = ...) -> None: ...

class ServerHello(_message.Message):
    __slots__ = ("interface_version", "catalogue_sha256", "default_deadline_ms", "checkpoint", "checkpoint_sha256")
    INTERFACE_VERSION_FIELD_NUMBER: _ClassVar[int]
    CATALOGUE_SHA256_FIELD_NUMBER: _ClassVar[int]
    DEFAULT_DEADLINE_MS_FIELD_NUMBER: _ClassVar[int]
    CHECKPOINT_FIELD_NUMBER: _ClassVar[int]
    CHECKPOINT_SHA256_FIELD_NUMBER: _ClassVar[int]
    interface_version: int
    catalogue_sha256: str
    default_deadline_ms: int
    checkpoint: str
    checkpoint_sha256: str
    def __init__(self, interface_version: _Optional[int] = ..., catalogue_sha256: _Optional[str] = ..., default_deadline_ms: _Optional[int] = ..., checkpoint: _Optional[str] = ..., checkpoint_sha256: _Optional[str] = ...) -> None: ...

class GameOpen(_message.Message):
    __slots__ = ("game_id", "game_record")
    GAME_ID_FIELD_NUMBER: _ClassVar[int]
    GAME_RECORD_FIELD_NUMBER: _ClassVar[int]
    game_id: str
    game_record: bytes
    def __init__(self, game_id: _Optional[str] = ..., game_record: _Optional[bytes] = ...) -> None: ...

class Ask(_message.Message):
    __slots__ = ("game_id", "seq", "records", "deadline_ms", "first")
    GAME_ID_FIELD_NUMBER: _ClassVar[int]
    SEQ_FIELD_NUMBER: _ClassVar[int]
    RECORDS_FIELD_NUMBER: _ClassVar[int]
    DEADLINE_MS_FIELD_NUMBER: _ClassVar[int]
    FIRST_FIELD_NUMBER: _ClassVar[int]
    game_id: str
    seq: int
    records: bytes
    deadline_ms: int
    first: int
    def __init__(self, game_id: _Optional[str] = ..., seq: _Optional[int] = ..., records: _Optional[bytes] = ..., deadline_ms: _Optional[int] = ..., first: _Optional[int] = ...) -> None: ...

class Picks(_message.Message):
    __slots__ = ("indices",)
    INDICES_FIELD_NUMBER: _ClassVar[int]
    indices: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, indices: _Optional[_Iterable[int]] = ...) -> None: ...

class Sampling(_message.Message):
    __slots__ = ("logp", "temperature", "greedy")
    LOGP_FIELD_NUMBER: _ClassVar[int]
    TEMPERATURE_FIELD_NUMBER: _ClassVar[int]
    GREEDY_FIELD_NUMBER: _ClassVar[int]
    logp: _containers.RepeatedScalarFieldContainer[float]
    temperature: float
    greedy: bool
    def __init__(self, logp: _Optional[_Iterable[float]] = ..., temperature: _Optional[float] = ..., greedy: _Optional[bool] = ...) -> None: ...

class Answer(_message.Message):
    __slots__ = ("game_id", "seq", "picks", "number", "fault", "sampling", "held")
    GAME_ID_FIELD_NUMBER: _ClassVar[int]
    SEQ_FIELD_NUMBER: _ClassVar[int]
    PICKS_FIELD_NUMBER: _ClassVar[int]
    NUMBER_FIELD_NUMBER: _ClassVar[int]
    FAULT_FIELD_NUMBER: _ClassVar[int]
    SAMPLING_FIELD_NUMBER: _ClassVar[int]
    HELD_FIELD_NUMBER: _ClassVar[int]
    game_id: str
    seq: int
    picks: Picks
    number: int
    fault: FaultReason
    sampling: Sampling
    held: int
    def __init__(self, game_id: _Optional[str] = ..., seq: _Optional[int] = ..., picks: _Optional[_Union[Picks, _Mapping]] = ..., number: _Optional[int] = ..., fault: _Optional[_Union[FaultReason, str]] = ..., sampling: _Optional[_Union[Sampling, _Mapping]] = ..., held: _Optional[int] = ...) -> None: ...

class Eval(_message.Message):
    __slots__ = ("game_id", "seq", "records", "want_value", "want_allocation")
    GAME_ID_FIELD_NUMBER: _ClassVar[int]
    SEQ_FIELD_NUMBER: _ClassVar[int]
    RECORDS_FIELD_NUMBER: _ClassVar[int]
    WANT_VALUE_FIELD_NUMBER: _ClassVar[int]
    WANT_ALLOCATION_FIELD_NUMBER: _ClassVar[int]
    game_id: str
    seq: int
    records: bytes
    want_value: bool
    want_allocation: bool
    def __init__(self, game_id: _Optional[str] = ..., seq: _Optional[int] = ..., records: _Optional[bytes] = ..., want_value: _Optional[bool] = ..., want_allocation: _Optional[bool] = ...) -> None: ...

class EvalReply(_message.Message):
    __slots__ = ("game_id", "seq", "failed", "value", "allocation")
    GAME_ID_FIELD_NUMBER: _ClassVar[int]
    SEQ_FIELD_NUMBER: _ClassVar[int]
    FAILED_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    ALLOCATION_FIELD_NUMBER: _ClassVar[int]
    game_id: str
    seq: int
    failed: bool
    value: float
    allocation: float
    def __init__(self, game_id: _Optional[str] = ..., seq: _Optional[int] = ..., failed: _Optional[bool] = ..., value: _Optional[float] = ..., allocation: _Optional[float] = ...) -> None: ...

class GameClose(_message.Message):
    __slots__ = ("game_id", "records", "first")
    GAME_ID_FIELD_NUMBER: _ClassVar[int]
    RECORDS_FIELD_NUMBER: _ClassVar[int]
    FIRST_FIELD_NUMBER: _ClassVar[int]
    game_id: str
    records: bytes
    first: int
    def __init__(self, game_id: _Optional[str] = ..., records: _Optional[bytes] = ..., first: _Optional[int] = ...) -> None: ...

class Closed(_message.Message):
    __slots__ = ("game_id", "held")
    GAME_ID_FIELD_NUMBER: _ClassVar[int]
    HELD_FIELD_NUMBER: _ClassVar[int]
    game_id: str
    held: int
    def __init__(self, game_id: _Optional[str] = ..., held: _Optional[int] = ...) -> None: ...

class Ping(_message.Message):
    __slots__ = ("nonce",)
    NONCE_FIELD_NUMBER: _ClassVar[int]
    nonce: int
    def __init__(self, nonce: _Optional[int] = ...) -> None: ...

class Drain(_message.Message):
    __slots__ = ("reason",)
    REASON_FIELD_NUMBER: _ClassVar[int]
    reason: str
    def __init__(self, reason: _Optional[str] = ...) -> None: ...
