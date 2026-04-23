"""
Data models for agent orchestration following Microsoft Agent Framework.
All models are strictly for coordination and aggregation - no business logic.
These Pydantic models ensure type safety, validation, and clear data contracts.
"""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from datetime import datetime
from enum import Enum


# ============================================================================
# ENUMS: Define fixed value choices for readiness domains and actions
# ============================================================================

class ReadinessDomain(str, Enum):
    """
    Readiness assessment domains enum.
    Each blocker is categorized into one of these domains so downstream
    systems know which team should address the issue.
    """
    MEDICAL = "medical"                          # Medical/lab readiness issues
    CLINICAL = "clinical"                        # Clinical/PT readiness issues
    CARE_COORDINATION = "care_coordination"      # Transport, pharmacy, social issues



# ============================================================================
# MODELS: Blocker and Readiness Result Structures
# ============================================================================

class Blocker(BaseModel):
    """
    Blocker entry tagged with domain for aggregation.
    When a readiness agent identifies a reason why a patient isn't ready,
    this model captures that reason with the domain it belongs to.
    
    Example: {"domain": "medical", "message": "Labs pending finalization"}
    """
    domain: ReadinessDomain = Field(..., description="Domain that identified the blocker")
    message: str = Field(..., description="Blocker message as returned by agent")


class ReadinessResult(BaseModel):
    """
    Result from a readiness assessment agent (Medical/Clinical/Care Coord).
    Each readiness agent returns this structure indicating if the domain is ready
    and listing any blockers (reasons why it's NOT ready).
    
    Example:
      ready=False, blockers=["Labs pending", "Physician clearance pending"]
    """
    ready: bool = Field(..., description="Whether this domain is ready")
    blockers: List[str] = Field(
        default_factory=list,
        description="Blocker messages (will be tagged with domain during aggregation)"
    )


# ============================================================================
# MODELS: Agent Input Structures - Data passed TO readiness agents
# ============================================================================

class MedicalReadinessInput(BaseModel):
    """
    Input to MedicalAgent.
    Contains ONLY the medical-related fields from master data.
    These exact fields are understood by MedicalAgent in Foundry.
    """
    labs_ready: bool                                # Whether all labs are finalized
    physician_clearance_flag: bool                  # Whether physician has cleared
    pending_medical_orders: Optional[List[str]] = None  # List of pending medical orders
    note_done: bool                                 # Whether medical notes are complete
    observation_completed: bool                     # Whether observations are completed


class ClinicalReadinessInput(BaseModel):
    """
    Input to ClinicalAgent.
    Contains ONLY the clinical-related fields from master data.
    These exact fields are understood by ClinicalAgent in Foundry.
    """
    vitals_stable: bool                 # Whether vitals are within normal range
    pt_summary_done: bool               # Whether PT summary is complete


class CareCoordinationReadinessInput(BaseModel):
    """
    Input to CareAgent.
    Contains ONLY the care coordination-related fields from master data.
    These exact fields are understood by CareAgent in Foundry.
    """
    transport_ready: bool               # Whether transport is arranged
    pharmacy_ready: bool                # Whether discharge medications are prepared
    followup_scheduled: bool             # Whether follow-up appointments are scheduled
    education_ready: bool                # Whether patient education is completed


# ============================================================================
# MODELS: Aggregation and Decision Models
# ============================================================================

class ReadinessSummary(BaseModel):
    """
    Per-domain readiness status after aggregation.
    Shows the overall readiness for each of the three domains.
    Used in final OrchestratorOutput to show detailed readiness breakdown.
    """
    medical: bool                       # Overall medical readiness
    clinical: bool                      # Overall clinical readiness
    care_coordination: bool             # Overall care coordination readiness


class NextAction(str, Enum):
    """
    Enum for next action after orchestration.
    Maps to which team should be notified based on blockers found.
    Orchestrator uses blocker domains to determine which action to take.
    """
    NOTIFY_PHYSICIAN = "notify_physician"                          # If medical blockers exist
    NOTIFY_CLINICAL_TEAM = "notify_clinical_team"                  # If clinical blockers exist
    NOTIFY_CARE_COORDINATION = "notify_care_coordination"          # If care coord blockers exist
    PROCEED_TO_FINAL_APPROVAL = "proceed_to_final_approval"        # If NO blockers (ready=true)



# ============================================================================
# MODELS: Final Orchestration Output Structure
# ============================================================================

class OrchestratorOutput(BaseModel):
    """
    Final orchestration output from OrchestratorAgent.
    This is the main result that contains:
    - Overall readiness decision (AND of all domains)
    - Per-domain readiness status
    - All blockers with domain tags
    - Next action to take
    - Audit trail for compliance/debugging
    """
    patient_id: str
    overall_readiness: bool = Field(
        ..., 
        description="Logical AND of all readiness results (true only if all domains ready)"
    )
    readiness_summary: ReadinessSummary = Field(
        ..., 
        description="Per-domain readiness status breakdown"
    )
    blockers: List[Blocker] = Field(
        default_factory=list,
        description="Tagged blockers with domain attribution for routing to right team"
    )
    next_action: NextAction = Field(
        ...,
        description="Next action based on blocker domains (which team to notify)"
    )
    aggregation_timestamp: datetime = Field(
        default_factory=datetime.utcnow,
        description="When aggregation occurred (for audit trail)"
    )
    agent_call_trace: Dict[str, Any] = Field(
        default_factory=dict,
        description="Audit trail of agent calls for determinism verification and debugging"
    )


class ExecutionInput(BaseModel):
    """
    Input to ExecutionAgent with final orchestration summary.
    ExecutionAgent receives this and handles downstream actions:
    notifications, workflows setup, HITL routing, etc.
    """
    patient_id: str
    orchestration_summary: OrchestratorOutput = Field(
        ..., 
        description="Complete orchestration output to execute on"
    )
    execution_timestamp: datetime = Field(
        default_factory=datetime.utcnow,
        description="When execution was triggered"
    )


class ContextBuildOutput(BaseModel):
    """
    Output from ContextBuilder - structured context JSON.
    ContextBuilder takes raw patient record (with only the supported fields)
    and structures it into three domain-specific inputs for readiness agents.
    
    SUPPORTED INPUT FIELDS (only these from master data):
    - PatientID
    - LabsReady, PhysicianClearanceFlag, PendingMedicalOrders, NoteDone, ObservationCompleted
    - VitalsStable, PTSummaryDone
    - TransportReady, PharmacyReady, FollowupScheduled, EducationReady
    - LastUpdated
    """
    patient_id: str = Field(..., description="Patient ID from master data")
    last_updated: datetime = Field(..., description="Timestamp of last update")
    medical_readiness: MedicalReadinessInput = Field(..., description="Medical domain inputs for MedicalAgent")
    clinical_readiness: ClinicalReadinessInput = Field(..., description="Clinical domain inputs for ClinicalAgent")
    care_coordination_readiness: CareCoordinationReadinessInput = Field(
        ..., 
        description="Care coordination domain inputs for CareAgent"
    )
    context_timestamp: datetime = Field(
        default_factory=datetime.utcnow,
        description="When context was structured"
    )


# ============================================================================
# MODELS: HTTP Request/Response Structures
# ============================================================================

class OrchestrationRequest(BaseModel):
    """
    HTTP request to trigger orchestration.
    Sent to POST /api/orchestrate endpoint containing raw patient data
    and an optional request ID for idempotency.
    """
    patient_record: Dict[str, Any] = Field(
        ...,
        description="Raw patient discharge record from database (unstructured)"
    )
    request_id: str = Field(
        default_factory=lambda: None,
        description="Idempotency key for request tracking and deduplication"
    )
    request_timestamp: datetime = Field(
        default_factory=datetime.utcnow,
        description="Request received timestamp"
    )


class OrchestrationResponse(BaseModel):
    """
    HTTP response with orchestration results.
    Returned to client with either success (orchestration_output) or 
    failure (error_details) information.
    """
    request_id: str                     # Echo back the request ID for tracking
    status: str = Field(..., description="Status: success, failure, or partial")
    orchestration_output: Optional[OrchestratorOutput] = None   # Only populated on success
    error_details: Optional[Dict[str, Any]] = None              # Only populated on failure
    processing_time_ms: float = Field(..., description="Total processing duration in milliseconds")
