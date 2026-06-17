from __future__ import annotations

from typing import Any, Dict

from fastapi import HTTPException


class ChunkTracker:
    @staticmethod
    def validate_index(chunk_index: int, total_chunks: int) -> None:
        if chunk_index < 0 or chunk_index >= total_chunks:
            raise HTTPException(
                status_code=400,
                detail=f"chunk_index must be between 0 and {total_chunks - 1}.",
            )

    @staticmethod
    def record_chunk(state: Dict[str, Any], chunk_index: int, chunk_size: int) -> Dict[str, Any]:
        total_chunks = int(state["total_chunks"])
        ChunkTracker.validate_index(chunk_index, total_chunks)

        received = list(state.get("received_chunks", []))
        if chunk_index not in received:
            received.append(chunk_index)
            received.sort()
            state["received_chunks"] = received
            state["bytes_received"] = int(state.get("bytes_received", 0)) + max(0, int(chunk_size))
        return state

    @staticmethod
    def missing_chunks(state: Dict[str, Any]) -> list[int]:
        total_chunks = int(state["total_chunks"])
        received = set(state.get("received_chunks", []))
        return [i for i in range(total_chunks) if i not in received]

