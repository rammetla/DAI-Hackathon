"""
Agent client for invoking agents via Microsoft Agent Framework (Azure AI Projects SDK).

Uses the proven responses.create() pattern with agent_reference for agent invocation.
Handles authentication, timeouts, and error handling gracefully.

KEY RESPONSIBILITIES:
1. Invoke agents via Azure AI Projects SDK responses API
2. Record all agent calls for audit trail
3. Handle errors and timeouts properly
4. Return structured agent responses
"""

import json
import logging
import ssl
import warnings
from typing import Any, Dict, Optional
from datetime import datetime

import urllib3
from azure.identity import DefaultAzureCredential
from azure.ai.projects import AIProjectClient

from models import (
    ReadinessResult, 
    MedicalReadinessInput, 
    ClinicalReadinessInput,
    CareCoordinationReadinessInput,
    ContextBuildOutput,
    OrchestratorOutput
)

logger = logging.getLogger(__name__)

# Disable SSL warnings for non-production testing
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Monkey-patch ssl to disable verification (TESTING ONLY - FIX IN PRODUCTION)
_orig_https_context = ssl.create_default_context

def _patched_https_context(*args, **kwargs):
    context = _orig_https_context(*args, **kwargs)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context

ssl.create_default_context = _patched_https_context


# ============================================================================
# EXCEPTION CLASSES
# ============================================================================

class AgentInvocationError(Exception):
    """Raised when agent invocation fails."""
    pass


# ============================================================================
# AGENT FRAMEWORK CLIENT
# ============================================================================

class AgentFrameworkClient:
    """
    Client for invoking agents via Microsoft Agent Framework.
    
    Uses Azure AI Projects SDK responses API with agent_reference pattern.
    
    This client invokes PRE-EXISTING AGENTS that are already deployed in Foundry:
    - ContextBuilder: Structures patient discharge readiness data
    - MedicalAgent: Assesses medical readiness (labs, clearance, orders)
    - ClinicalAgent: Assesses clinical readiness (vitals, PT summary)
    - CareAgent: Assesses care coordination readiness (transport, pharmacy, followup)
    - OrchestratorAgent: Makes final discharge decision based on all readiness assessments
    - ExecutionAgent: Executes the discharge plan
    
    IMPORTANT: This client does NOT create agents - it communicates with existing
    agents deployed in Azure AI Foundry. The agents are already running and ready
    to accept requests.
    
    Usage Example:
        client = AgentFrameworkClient(foundry_endpoint)
        
        # Prepare test patient data
        patient_data = {
            "PatientID": "P003",
            "LabsReady": True,
            "PhysicianClearanceFlag": True,
            "PendingMedicalOrders": False,
            "VitalsStable": True,
            "PTSummaryDone": False,
            "TransportReady": False,
            "PharmacyReady": True,
            "FollowupScheduled": True,
            "LastUpdated": "2026-03-29T14:00:00Z"
        }
        
        # Invoke the ContextBuilder agent
        result = client.invoke_context_builder(patient_data)
        
        # Get audit trail of all agent calls
        audit_log = client.get_audit_log()
    """

    def __init__(self, foundry_endpoint: str, credential: Optional[Any] = None):
        """
        Initialize agent client.
        
        Args:
            foundry_endpoint: Azure AI Foundry endpoint URL
            credential: Azure credential (defaults to DefaultAzureCredential)
        """
        self.foundry_endpoint = foundry_endpoint.rstrip("/")
        self.credential = credential or DefaultAzureCredential()
        self.project_client: Optional[AIProjectClient] = None
        self.openai_client = None
        self.call_audit_log: Dict[str, Any] = {}
        
        # Initialize project and OpenAI clients
        self._initialize_clients()

    def _initialize_clients(self):
        """Initialize Azure AI Projects and OpenAI clients."""
        try:
            self.project_client = AIProjectClient(
                endpoint=self.foundry_endpoint,
                credential=self.credential,
            )
            self.openai_client = self.project_client.get_openai_client()
            logger.info(f"Agent client initialized with endpoint: {self.foundry_endpoint}")
        except Exception as e:
            logger.error(f"Failed to initialize agent client: {e}")
            raise AgentInvocationError(f"Client initialization failed: {e}")

    def _invoke_agent(
        self, 
        agent_name: str, 
        agent_version: str,
        input_data: Dict[str, Any],
        timeout: int = 30
    ) -> str:
        """
        Internal method to invoke an EXISTING agent via responses API.
        
        This method calls agents that are already deployed in Azure AI Foundry.
        It does not create or configure agents - it only sends requests to them.
        
        Args:
            agent_name: Name of the agent (e.g., "ContextBuilder", "MedicalAgent")
            agent_version: Version of the agent (e.g., "2")
            input_data: Input data to pass to the agent (will be JSON-encoded)
            timeout: Timeout in seconds
            
        Returns:
            Agent response as string (typically JSON-formatted)
            
        Raises:
            AgentInvocationError: If invocation fails
        """
        try:
            logger.debug(f"Invoking EXISTING agent {agent_name}:{agent_version} with input: {input_data}")
            
            # Call the existing agent via responses.create() API
            response = self.openai_client.responses.create(
                input=[{
                    "role": "user",
                    "content": json.dumps(input_data)
                }],
                extra_body={
                    "agent_reference": {
                        "name": agent_name,
                        "version": agent_version,
                        "type": "agent_reference"
                    }
                },
                timeout=timeout
            )
            
            # Extract response text
            response_text = response.output_text
            
            # Log the call for audit trail
            call_record = {
                "agent": agent_name,
                "version": agent_version,
                "timestamp": datetime.utcnow().isoformat(),
                "input": input_data,
                "response_length": len(response_text),
                "status": "success"
            }
            self.call_audit_log[f"{agent_name}_{datetime.utcnow().timestamp()}"] = call_record
            
            logger.info(f"EXISTING agent {agent_name} successfully invoked")
            return response_text
            
        except Exception as e:
            logger.error(f"EXISTING agent {agent_name} invocation failed: {e}")
            
            # Log failure
            call_record = {
                "agent": agent_name,
                "version": agent_version,
                "timestamp": datetime.utcnow().isoformat(),
                "input": input_data,
                "error": str(e),
                "status": "failed"
            }
            self.call_audit_log[f"{agent_name}_fail_{datetime.utcnow().timestamp()}"] = call_record
            
            raise AgentInvocationError(
                f"Failed to invoke agent {agent_name}: {e}"
            ) from e

    def _parse_json_response(self, response_text: str, agent_name: str) -> Dict[str, Any]:
        """
        Parse JSON response from agent.
        
        Args:
            response_text: Raw response from agent
            agent_name: Agent name (for logging)
            
        Returns:
            Parsed JSON as dictionary
        """
        try:
            return json.loads(response_text)
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON response from {agent_name}")
            raise AgentInvocationError(
                f"Agent {agent_name} returned invalid JSON: {e}"
            ) from e

    # ========================================================================
    # READINESS AGENT INVOCATIONS
    # ========================================================================

    def invoke_context_builder(self, master_data: Dict[str, Any]) -> ContextBuildOutput:
        """
        Invoke ContextBuilder agent to build unified context from master data.
        
        This agent takes patient discharge readiness data and structures it for
        downstream processing by specialty agents.
        
        Args:
            master_data: Patient master data with discharge readiness fields:
                - PatientID (str): Unique patient identifier (e.g., "P003")
                - LabsReady (bool): Lab tests completed
                - PhysicianClearanceFlag (bool): Doctor approved discharge
                - PendingMedicalOrders (bool): Any pending medical orders
                - VitalsStable (bool): Vital signs are stable
                - PTSummaryDone (bool): PT (Physical Therapy) summary completed
                - TransportReady (bool): Discharge transport arranged
                - PharmacyReady (bool): Pharmacy discharge medications ready
                - FollowupScheduled (bool): Follow-up appointment scheduled
                - LastUpdated (str): ISO timestamp of last data update
                
            Example:
                {
                    "PatientID": "P003",
                    "LabsReady": True,
                    "PhysicianClearanceFlag": True,
                    "PendingMedicalOrders": False,
                    "VitalsStable": True,
                    "PTSummaryDone": False,
                    "TransportReady": False,
                    "PharmacyReady": True,
                    "FollowupScheduled": True,
                    "LastUpdated": "2026-03-29T14:00:00Z"
                }
            
        Returns:
            ContextBuildOutput: Structured response with organized readiness data
        """
        logger.info("Invoking ContextBuilder agent")
        
        # Build input with all discharge readiness fields
        input_data = {
            "PatientID": master_data.get("PatientID"),
            "LabsReady": master_data.get("LabsReady", False),
            "PhysicianClearanceFlag": master_data.get("PhysicianClearanceFlag", False),
            "PendingMedicalOrders": master_data.get("PendingMedicalOrders", False),
            "VitalsStable": master_data.get("VitalsStable", False),
            "PTSummaryDone": master_data.get("PTSummaryDone", False),
            "TransportReady": master_data.get("TransportReady", False),
            "PharmacyReady": master_data.get("PharmacyReady", False),
            "FollowupScheduled": master_data.get("FollowupScheduled", False),
            "LastUpdated": master_data.get("LastUpdated")
        }
        
        # Invoke the existing ContextBuilder agent in Foundry
        response_text = self._invoke_agent("ContextBuilder", "2", input_data)
        response_json = self._parse_json_response(response_text, "ContextBuilder")
        
        logger.debug(f"ContextBuilder response: {response_json}")
        return ContextBuildOutput(**response_json)

    def invoke_medical_readiness_agent(self, context: Dict[str, Any]) -> ReadinessResult:
        """
        Invoke EXISTING MedicalAgent to assess medical readiness.
        
        Evaluates: labs completeness, physician clearance, pending orders.
        
        Args:
            context: Output from ContextBuilder with medical_readiness section
            
        Returns:
            ReadinessResult with medical readiness assessment
        """
        logger.info("Invoking EXISTING MedicalAgent")
        
        input_data = {
            "patient_id": context.get("patient", {}).get("patient_id"),
            "labs_ready": context.get("medical_readiness", {}).get("labs_ready", False),
            "physician_clearance": context.get("medical_readiness", {}).get("physician_clearance_flag", False),
            "pending_orders": context.get("medical_readiness", {}).get("pending_medical_orders", False)
        }
        
        response_text = self._invoke_agent("MedicalAgent", "2", input_data)
        response_json = self._parse_json_response(response_text, "MedicalAgent")
        
        return ReadinessResult(**response_json)

    def invoke_clinical_readiness_agent(self, context: Dict[str, Any]) -> ReadinessResult:
        """
        Invoke EXISTING ClinicalAgent to assess clinical readiness.
        
        Evaluates: vital signs stability, PT (Physical Therapy) summary completion.
        
        Args:
            context: Output from ContextBuilder with clinical_readiness section
            
        Returns:
            ReadinessResult with clinical readiness assessment
        """
        logger.info("Invoking EXISTING ClinicalAgent")
        
        input_data = {
            "patient_id": context.get("patient", {}).get("patient_id"),
            "vitals_stable": context.get("clinical_readiness", {}).get("vitals_stable", False),
            "pt_summary_done": context.get("clinical_readiness", {}).get("pt_summary_done", False)
        }
        
        response_text = self._invoke_agent("ClinicalAgent", "2", input_data)
        response_json = self._parse_json_response(response_text, "ClinicalAgent")
        
        return ReadinessResult(**response_json)

    def invoke_care_coordination_readiness_agent(self, context: Dict[str, Any]) -> ReadinessResult:
        """
        Invoke EXISTING CareAgent to assess care coordination readiness.
        
        Evaluates: transport availability, pharmacy readiness, follow-up scheduling.
        
        Args:
            context: Output from ContextBuilder with care_coordination_readiness section
            
        Returns:
            ReadinessResult with care coordination readiness assessment
        """
        logger.info("Invoking EXISTING CareAgent")
        
        input_data = {
            "patient_id": context.get("patient", {}).get("patient_id"),
            "transport_ready": context.get("care_coordination_readiness", {}).get("transport_ready", False),
            "pharmacy_ready": context.get("care_coordination_readiness", {}).get("pharmacy_ready", False),
            "followup_scheduled": context.get("care_coordination_readiness", {}).get("followup_scheduled", False)
        }
        
        response_text = self._invoke_agent("CareAgent", "2", input_data)
        response_json = self._parse_json_response(response_text, "CareAgent")
        
        return ReadinessResult(**response_json)

    def invoke_orchestrator_agent(self, readiness_results: Dict[str, ReadinessResult]) -> OrchestratorOutput:
        """
        Invoke EXISTING OrchestratorAgent to make final discharge decision.
        
        Takes readiness assessments from all specialty agents and determines
        whether patient is ready for discharge.
        
        Args:
            readiness_results: Dictionary of readiness results from MedicalAgent,
                             ClinicalAgent, and CareAgent
            
        Returns:
            OrchestratorOutput with discharge decision and rationale
        """
        logger.info("Invoking EXISTING OrchestratorAgent")
        
        input_data = {
            "medical_readiness": readiness_results.get("medical", {}).dict(),
            "clinical_readiness": readiness_results.get("clinical", {}).dict(),
            "care_coordination_readiness": readiness_results.get("care", {}).dict()
        }
        
        response_text = self._invoke_agent("OrchestratorAgent", "2", input_data)
        response_json = self._parse_json_response(response_text, "OrchestratorAgent")
        
        return OrchestratorOutput(**response_json)

    def invoke_execution_agent(self, discharge_plan: Dict[str, Any]) -> Dict[str, Any]:
        """
        Invoke EXISTING ExecutionAgent to carry out the discharge plan.
        
        Executes all actions required to discharge the patient (notify providers,
        arrange transport, prepare discharge documents, etc.).
        
        Args:
            discharge_plan: Plan from OrchestratorAgent
            
        Returns:
            Execution results and confirmation
        """
        logger.info("Invoking EXISTING ExecutionAgent")
        
        response_text = self._invoke_agent("ExecutionAgent", "1", discharge_plan)
        response_json = self._parse_json_response(response_text, "ExecutionAgent")
        
        return response_json

    def get_audit_log(self) -> Dict[str, Any]:
        """Get all recorded agent invocations for audit trail."""
        return self.call_audit_log.copy()

    def close(self):
        """Clean up resources."""
        if self.project_client:
            # Cleanup if needed
            pass
        logger.info("Agent client closed")
