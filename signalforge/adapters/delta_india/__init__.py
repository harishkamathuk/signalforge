"""Delta India historical market-data adapter package."""

from signalforge.adapters.delta_india.historical_adapter import (
    AcquisitionPlan,
    AcquisitionResult,
    AcquisitionStatus,
    ChunkSpec,
    DeltaIndiaHistoricalAdapter,
    HistoricalAcquisitionRequest,
    MockHttpResponse,
    TrustedAcquisitionPolicy,
)

__all__ = [
    "AcquisitionPlan",
    "AcquisitionResult",
    "AcquisitionStatus",
    "ChunkSpec",
    "DeltaIndiaHistoricalAdapter",
    "HistoricalAcquisitionRequest",
    "MockHttpResponse",
    "TrustedAcquisitionPolicy",
]
