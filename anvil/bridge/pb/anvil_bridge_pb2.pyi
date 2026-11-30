from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class AnswerShape(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    SELECT_ONE: _ClassVar[AnswerShape]
    SELECT_K: _ClassVar[AnswerShape]
    INT_IN_RANGE: _ClassVar[AnswerShape]
    BOOL: _ClassVar[AnswerShape]
    ORDER_N: _ClassVar[AnswerShape]
    CONSTRUCT: _ClassVar[AnswerShape]
SELECT_ONE: AnswerShape
SELECT_K: AnswerShape
INT_IN_RANGE: AnswerShape
BOOL: AnswerShape
ORDER_N: AnswerShape
CONSTRUCT: AnswerShape

class WorkerMsg(_message.Message):
    __slots__ = ("hello", "game_start", "request", "game_end", "ping")
    HELLO_FIELD_NUMBER: _ClassVar[int]
    GAME_START_FIELD_NUMBER: _ClassVar[int]
    REQUEST_FIELD_NUMBER: _ClassVar[int]
    GAME_END_FIELD_NUMBER: _ClassVar[int]
    PING_FIELD_NUMBER: _ClassVar[int]
    hello: WorkerHello
    game_start: GameStart
    request: DecisionRequest
    game_end: GameEnd
    ping: Ping
    def __init__(self, hello: _Optional[_Union[WorkerHello, _Mapping]] = ..., game_start: _Optional[_Union[GameStart, _Mapping]] = ..., request: _Optional[_Union[DecisionRequest, _Mapping]] = ..., game_end: _Optional[_Union[GameEnd, _Mapping]] = ..., ping: _Optional[_Union[Ping, _Mapping]] = ...) -> None: ...

class ServerMsg(_message.Message):
    __slots__ = ("hello", "response", "drain", "ping")
    HELLO_FIELD_NUMBER: _ClassVar[int]
    RESPONSE_FIELD_NUMBER: _ClassVar[int]
    DRAIN_FIELD_NUMBER: _ClassVar[int]
    PING_FIELD_NUMBER: _ClassVar[int]
    hello: ServerHello
    response: DecisionResponse
    drain: Drain
    ping: Ping
    def __init__(self, hello: _Optional[_Union[ServerHello, _Mapping]] = ..., response: _Optional[_Union[DecisionResponse, _Mapping]] = ..., drain: _Optional[_Union[Drain, _Mapping]] = ..., ping: _Optional[_Union[Ping, _Mapping]] = ...) -> None: ...

class WorkerHello(_message.Message):
    __slots__ = ("protocol_version", "worker_id", "engine_commit", "fork_commit", "capabilities")
    PROTOCOL_VERSION_FIELD_NUMBER: _ClassVar[int]
    WORKER_ID_FIELD_NUMBER: _ClassVar[int]
    ENGINE_COMMIT_FIELD_NUMBER: _ClassVar[int]
    FORK_COMMIT_FIELD_NUMBER: _ClassVar[int]
    CAPABILITIES_FIELD_NUMBER: _ClassVar[int]
    protocol_version: int
    worker_id: str
    engine_commit: str
    fork_commit: str
    capabilities: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, protocol_version: _Optional[int] = ..., worker_id: _Optional[str] = ..., engine_commit: _Optional[str] = ..., fork_commit: _Optional[str] = ..., capabilities: _Optional[_Iterable[str]] = ...) -> None: ...

class ServerHello(_message.Message):
    __slots__ = ("protocol_version", "bridged_tags", "one_shot_cast", "default_deadline_ms")
    PROTOCOL_VERSION_FIELD_NUMBER: _ClassVar[int]
    BRIDGED_TAGS_FIELD_NUMBER: _ClassVar[int]
    ONE_SHOT_CAST_FIELD_NUMBER: _ClassVar[int]
    DEFAULT_DEADLINE_MS_FIELD_NUMBER: _ClassVar[int]
    protocol_version: int
    bridged_tags: _containers.RepeatedScalarFieldContainer[str]
    one_shot_cast: bool
    default_deadline_ms: int
    def __init__(self, protocol_version: _Optional[int] = ..., bridged_tags: _Optional[_Iterable[str]] = ..., one_shot_cast: _Optional[bool] = ..., default_deadline_ms: _Optional[int] = ...) -> None: ...

class GameStart(_message.Message):
    __slots__ = ("game_id", "seed", "format_tag", "decks", "provenance", "header")
    GAME_ID_FIELD_NUMBER: _ClassVar[int]
    SEED_FIELD_NUMBER: _ClassVar[int]
    FORMAT_TAG_FIELD_NUMBER: _ClassVar[int]
    DECKS_FIELD_NUMBER: _ClassVar[int]
    PROVENANCE_FIELD_NUMBER: _ClassVar[int]
    HEADER_FIELD_NUMBER: _ClassVar[int]
    game_id: str
    seed: int
    format_tag: str
    decks: _containers.RepeatedCompositeFieldContainer[DeckRef]
    provenance: str
    header: bytes
    def __init__(self, game_id: _Optional[str] = ..., seed: _Optional[int] = ..., format_tag: _Optional[str] = ..., decks: _Optional[_Iterable[_Union[DeckRef, _Mapping]]] = ..., provenance: _Optional[str] = ..., header: _Optional[bytes] = ...) -> None: ...

class DeckRef(_message.Message):
    __slots__ = ("name", "content_hash")
    NAME_FIELD_NUMBER: _ClassVar[int]
    CONTENT_HASH_FIELD_NUMBER: _ClassVar[int]
    name: str
    content_hash: str
    def __init__(self, name: _Optional[str] = ..., content_hash: _Optional[str] = ...) -> None: ...

class Option(_message.Message):
    __slots__ = ("id", "label", "features")
    ID_FIELD_NUMBER: _ClassVar[int]
    LABEL_FIELD_NUMBER: _ClassVar[int]
    FEATURES_FIELD_NUMBER: _ClassVar[int]
    id: int
    label: str
    features: bytes
    def __init__(self, id: _Optional[int] = ..., label: _Optional[str] = ..., features: _Optional[bytes] = ...) -> None: ...

class Constraints(_message.Message):
    __slots__ = ("min", "max", "k", "repeat")
    MIN_FIELD_NUMBER: _ClassVar[int]
    MAX_FIELD_NUMBER: _ClassVar[int]
    K_FIELD_NUMBER: _ClassVar[int]
    REPEAT_FIELD_NUMBER: _ClassVar[int]
    min: int
    max: int
    k: int
    repeat: bool
    def __init__(self, min: _Optional[int] = ..., max: _Optional[int] = ..., k: _Optional[int] = ..., repeat: _Optional[bool] = ...) -> None: ...

class DecisionRequest(_message.Message):
    __slots__ = ("game_id", "decision_seq", "decision_tag", "shape", "options", "constraints", "context", "observation", "retry_of", "deadline_ms", "forbid_decline", "echo_answer")
    GAME_ID_FIELD_NUMBER: _ClassVar[int]
    DECISION_SEQ_FIELD_NUMBER: _ClassVar[int]
    DECISION_TAG_FIELD_NUMBER: _ClassVar[int]
    SHAPE_FIELD_NUMBER: _ClassVar[int]
    OPTIONS_FIELD_NUMBER: _ClassVar[int]
    CONSTRAINTS_FIELD_NUMBER: _ClassVar[int]
    CONTEXT_FIELD_NUMBER: _ClassVar[int]
    OBSERVATION_FIELD_NUMBER: _ClassVar[int]
    RETRY_OF_FIELD_NUMBER: _ClassVar[int]
    DEADLINE_MS_FIELD_NUMBER: _ClassVar[int]
    FORBID_DECLINE_FIELD_NUMBER: _ClassVar[int]
    ECHO_ANSWER_FIELD_NUMBER: _ClassVar[int]
    game_id: str
    decision_seq: int
    decision_tag: str
    shape: AnswerShape
    options: _containers.RepeatedCompositeFieldContainer[Option]
    constraints: Constraints
    context: bytes
    observation: bytes
    retry_of: int
    deadline_ms: int
    forbid_decline: bool
    echo_answer: DecisionResponse
    def __init__(self, game_id: _Optional[str] = ..., decision_seq: _Optional[int] = ..., decision_tag: _Optional[str] = ..., shape: _Optional[_Union[AnswerShape, str]] = ..., options: _Optional[_Iterable[_Union[Option, _Mapping]]] = ..., constraints: _Optional[_Union[Constraints, _Mapping]] = ..., context: _Optional[bytes] = ..., observation: _Optional[bytes] = ..., retry_of: _Optional[int] = ..., deadline_ms: _Optional[int] = ..., forbid_decline: _Optional[bool] = ..., echo_answer: _Optional[_Union[DecisionResponse, _Mapping]] = ...) -> None: ...

class IndexList(_message.Message):
    __slots__ = ("indices",)
    INDICES_FIELD_NUMBER: _ClassVar[int]
    indices: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, indices: _Optional[_Iterable[int]] = ...) -> None: ...

class DecisionResponse(_message.Message):
    __slots__ = ("decision_seq", "index", "indices", "value", "flag", "ordering", "construct", "fallback", "yield_directive", "index_lists")
    DECISION_SEQ_FIELD_NUMBER: _ClassVar[int]
    INDEX_FIELD_NUMBER: _ClassVar[int]
    INDICES_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    FLAG_FIELD_NUMBER: _ClassVar[int]
    ORDERING_FIELD_NUMBER: _ClassVar[int]
    CONSTRUCT_FIELD_NUMBER: _ClassVar[int]
    FALLBACK_FIELD_NUMBER: _ClassVar[int]
    YIELD_DIRECTIVE_FIELD_NUMBER: _ClassVar[int]
    INDEX_LISTS_FIELD_NUMBER: _ClassVar[int]
    decision_seq: int
    index: int
    indices: IndexList
    value: int
    flag: bool
    ordering: IndexList
    construct: Construct
    fallback: bool
    yield_directive: bytes
    index_lists: _containers.RepeatedCompositeFieldContainer[IndexList]
    def __init__(self, decision_seq: _Optional[int] = ..., index: _Optional[int] = ..., indices: _Optional[_Union[IndexList, _Mapping]] = ..., value: _Optional[int] = ..., flag: _Optional[bool] = ..., ordering: _Optional[_Union[IndexList, _Mapping]] = ..., construct: _Optional[_Union[Construct, _Mapping]] = ..., fallback: _Optional[bool] = ..., yield_directive: _Optional[bytes] = ..., index_lists: _Optional[_Iterable[_Union[IndexList, _Mapping]]] = ...) -> None: ...

class Construct(_message.Message):
    __slots__ = ("attack_map", "block_map", "target_plan", "cast_plan")
    ATTACK_MAP_FIELD_NUMBER: _ClassVar[int]
    BLOCK_MAP_FIELD_NUMBER: _ClassVar[int]
    TARGET_PLAN_FIELD_NUMBER: _ClassVar[int]
    CAST_PLAN_FIELD_NUMBER: _ClassVar[int]
    attack_map: AttackMap
    block_map: BlockMap
    target_plan: TargetPlan
    cast_plan: CastPlan
    def __init__(self, attack_map: _Optional[_Union[AttackMap, _Mapping]] = ..., block_map: _Optional[_Union[BlockMap, _Mapping]] = ..., target_plan: _Optional[_Union[TargetPlan, _Mapping]] = ..., cast_plan: _Optional[_Union[CastPlan, _Mapping]] = ...) -> None: ...

class AttackMap(_message.Message):
    __slots__ = ("assignments",)
    class Assignment(_message.Message):
        __slots__ = ("attacker", "defender")
        ATTACKER_FIELD_NUMBER: _ClassVar[int]
        DEFENDER_FIELD_NUMBER: _ClassVar[int]
        attacker: EntityRef
        defender: EntityRef
        def __init__(self, attacker: _Optional[_Union[EntityRef, _Mapping]] = ..., defender: _Optional[_Union[EntityRef, _Mapping]] = ...) -> None: ...
    ASSIGNMENTS_FIELD_NUMBER: _ClassVar[int]
    assignments: _containers.RepeatedCompositeFieldContainer[AttackMap.Assignment]
    def __init__(self, assignments: _Optional[_Iterable[_Union[AttackMap.Assignment, _Mapping]]] = ...) -> None: ...

class BlockMap(_message.Message):
    __slots__ = ("assignments",)
    class Assignment(_message.Message):
        __slots__ = ("blocker", "attacker")
        BLOCKER_FIELD_NUMBER: _ClassVar[int]
        ATTACKER_FIELD_NUMBER: _ClassVar[int]
        blocker: EntityRef
        attacker: EntityRef
        def __init__(self, blocker: _Optional[_Union[EntityRef, _Mapping]] = ..., attacker: _Optional[_Union[EntityRef, _Mapping]] = ...) -> None: ...
    ASSIGNMENTS_FIELD_NUMBER: _ClassVar[int]
    assignments: _containers.RepeatedCompositeFieldContainer[BlockMap.Assignment]
    def __init__(self, assignments: _Optional[_Iterable[_Union[BlockMap.Assignment, _Mapping]]] = ...) -> None: ...

class TargetPlan(_message.Message):
    __slots__ = ("requirements",)
    class Requirement(_message.Message):
        __slots__ = ("candidate_options",)
        CANDIDATE_OPTIONS_FIELD_NUMBER: _ClassVar[int]
        candidate_options: _containers.RepeatedScalarFieldContainer[int]
        def __init__(self, candidate_options: _Optional[_Iterable[int]] = ...) -> None: ...
    REQUIREMENTS_FIELD_NUMBER: _ClassVar[int]
    requirements: _containers.RepeatedCompositeFieldContainer[TargetPlan.Requirement]
    def __init__(self, requirements: _Optional[_Iterable[_Union[TargetPlan.Requirement, _Mapping]]] = ...) -> None: ...

class CastPlan(_message.Message):
    __slots__ = ("spell_option", "mode_options", "x_value", "targets", "optional_cost_options", "payment_class_options", "target_refs", "has_x", "host_level")
    SPELL_OPTION_FIELD_NUMBER: _ClassVar[int]
    MODE_OPTIONS_FIELD_NUMBER: _ClassVar[int]
    X_VALUE_FIELD_NUMBER: _ClassVar[int]
    TARGETS_FIELD_NUMBER: _ClassVar[int]
    OPTIONAL_COST_OPTIONS_FIELD_NUMBER: _ClassVar[int]
    PAYMENT_CLASS_OPTIONS_FIELD_NUMBER: _ClassVar[int]
    TARGET_REFS_FIELD_NUMBER: _ClassVar[int]
    HAS_X_FIELD_NUMBER: _ClassVar[int]
    HOST_LEVEL_FIELD_NUMBER: _ClassVar[int]
    spell_option: int
    mode_options: _containers.RepeatedScalarFieldContainer[int]
    x_value: int
    targets: TargetPlan
    optional_cost_options: _containers.RepeatedScalarFieldContainer[int]
    payment_class_options: _containers.RepeatedScalarFieldContainer[int]
    target_refs: _containers.RepeatedCompositeFieldContainer[EntityRef]
    has_x: bool
    host_level: bool
    def __init__(self, spell_option: _Optional[int] = ..., mode_options: _Optional[_Iterable[int]] = ..., x_value: _Optional[int] = ..., targets: _Optional[_Union[TargetPlan, _Mapping]] = ..., optional_cost_options: _Optional[_Iterable[int]] = ..., payment_class_options: _Optional[_Iterable[int]] = ..., target_refs: _Optional[_Iterable[_Union[EntityRef, _Mapping]]] = ..., has_x: _Optional[bool] = ..., host_level: _Optional[bool] = ...) -> None: ...

class EntityRef(_message.Message):
    __slots__ = ("entity", "player", "ns")
    ENTITY_FIELD_NUMBER: _ClassVar[int]
    PLAYER_FIELD_NUMBER: _ClassVar[int]
    NS_FIELD_NUMBER: _ClassVar[int]
    entity: int
    player: int
    ns: int
    def __init__(self, entity: _Optional[int] = ..., player: _Optional[int] = ..., ns: _Optional[int] = ...) -> None: ...

class GameEnd(_message.Message):
    __slots__ = ("game_id", "winner", "turns", "wall_ms", "decisions_by_tag", "fallback_count", "fallback_reasons", "draw_clock_hit")
    class DecisionsByTagEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: int
        def __init__(self, key: _Optional[str] = ..., value: _Optional[int] = ...) -> None: ...
    GAME_ID_FIELD_NUMBER: _ClassVar[int]
    WINNER_FIELD_NUMBER: _ClassVar[int]
    TURNS_FIELD_NUMBER: _ClassVar[int]
    WALL_MS_FIELD_NUMBER: _ClassVar[int]
    DECISIONS_BY_TAG_FIELD_NUMBER: _ClassVar[int]
    FALLBACK_COUNT_FIELD_NUMBER: _ClassVar[int]
    FALLBACK_REASONS_FIELD_NUMBER: _ClassVar[int]
    DRAW_CLOCK_HIT_FIELD_NUMBER: _ClassVar[int]
    game_id: str
    winner: str
    turns: int
    wall_ms: int
    decisions_by_tag: _containers.ScalarMap[str, int]
    fallback_count: int
    fallback_reasons: _containers.RepeatedScalarFieldContainer[str]
    draw_clock_hit: bool
    def __init__(self, game_id: _Optional[str] = ..., winner: _Optional[str] = ..., turns: _Optional[int] = ..., wall_ms: _Optional[int] = ..., decisions_by_tag: _Optional[_Mapping[str, int]] = ..., fallback_count: _Optional[int] = ..., fallback_reasons: _Optional[_Iterable[str]] = ..., draw_clock_hit: _Optional[bool] = ...) -> None: ...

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
