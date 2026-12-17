"""The wire's Python stubs, generated from `anvil/v2/contract/wire.proto` and never edited.

    uv run python -m grpc_tools.protoc -I anvil/v2/contract --python_out=anvil/v2/pb \
        --pyi_out=anvil/v2/pb --grpc_python_out=anvil/v2/pb anvil/v2/contract/wire.proto
    sed -i 's/^import wire_pb2 as/from anvil.v2.pb import wire_pb2 as/' anvil/v2/pb/wire_pb2_grpc.py

`PROTO_SHA256` is the hash of the proto they were generated from; a test
fails when the contract's file has moved on from it.
"""

PROTO_SHA256 = "b5d18327d6e6ed34101e89c6638d64cd1e13df958a1807c2fe82e623dcda2411"
