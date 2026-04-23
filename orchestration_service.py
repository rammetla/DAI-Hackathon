"""
Orchestration service implementing Microsoft Agent Framework workflow.
Coordinates agent invocation following the specified flow:

ORCHESTRATION FLOW (Exact sequence as required):
1. Trigger: HTTP request or Event Hub message
2. Invoke ContextBuilder → returns structured context
3. Invoke OrchestratorAgent which:
   a. Invokes MedicalAgent (parallel)
   b. Invokes ClinicalAgent (parallel)
   c. Invokes CareAgent (parallel)
   d. Aggregates all results
   e. Invokes ExecutionAgent with final summary

KEY PRINCIPLE:
No business logic, reasoning, or prompt modification in this code.
All agent intelligence defined in Azure AI Foundry system prompts.
Python only coordinates, routes, and aggregates agent calls.
"""

import logging
import asyncio
from typing import Any, Dict, Optional
from datetime import datetime
import time

from agent_client import AgentFrameworkClient, AgentInvocationError
from models import (
    OrchestrationRequest,
    OrchestrationResponse,
    ContextBuildOutput,
    OrchestratorOutput,
    ReadinessDomain,
    Blocker,
    NextAction
)

logger = logging.getLogger(__name__)


# ============================================================================
# EXCEPTION CLASS
# ============================================================================

class OrchestrationError(Exception):
    """
    Raised when orchestration workflow fails.
    Wraps agent invocation errors with workflow context.
    """
    pass


# ============================================================================
# ORCHESTRATION SERVICE
# ============================================================================

class ReadinessOrchestrator:
    """
    Orchestrates multi-agent readiness assessment workflow.
    Implements deterministic, auditable coordination following Microsoft Agent Framework.
    
    This is the main orchestration coordinator that:
    1. Manages the complete workflow from trigger to final result
    2. Invokes agents in the correct sequence
    3. Handles failures gracefully
    4. Measures performance
    5. Returns structured results
    
    No business logic here - just coordination of pre-built agents.
    """

    def __init__(self, foundry_endpoint: str, credential: Optional[Any] = None):
        """
        Initialize orchestrator.
        
        Args:
            foundry_endpoint: Azure AI Foundry endpoint URL
                             e.g., "https://my-foundry.openai.azure.com"
            credential: Azure credential object (optional)
        """
        self.foundry_endpoint = foundry_endpoint
        self.credential = credential
        self.client: Optional[AgentFrameworkClient] = None

    async def orchestrate(self, request: OrchestrationRequest) -> OrchestrationResponse:
        """
        Execute complete orchestration workflow end-to-end.
        
        ORCHESTRATION FLOW (exact implementation of required flow):
        1. Invoke ContextBuilder with patient record
        2. Invoke OrchestratorAgent which:
           a. Invoke MedicalAgent (parallel exec)
           b. Invoke ClinicalAgent (parallel exec)
           c. Invoke CareAgent (parallel exec)
           d. Aggregate results into final decision
           e. Invoke ExecutionAgent with final summary
        
        Handles all errors and returns structured response.
        
        Args:
            request: OrchestrationRequest with patient discharge record
            
        Returns:
            OrchestrationResponse with results or error details
        """
        start_time = time.time()  # Track total processing time
        
        # Generate request ID if not provided (for tracking)
        request_id = request.request_id or f"orchestration_{datetime.utcnow().timestamp()}"
        
        try:
            logger.info(f"Starting orchestration flow for request {request_id}")

            # Create client that will invoke all agents
            async with AgentFrameworkClient(
                self.foundry_endpoint,
                self.credential
            ) as client:
                self.client = client

                # ============================================================
                # STEP 1: Invoke ContextBuilder
                # ============================================================
                logger.info(f"[{request_id}] Step 1: Invoking ContextBuilder")
                context_output = await client.invoke_context_builder_agent(
                    request.patient_record
                )
                logger.info(f"[{request_id}] ContextBuilder succeeded for patient "
                           f"{context_output.patient_id}")

                # ============================================================
                # STEP 2: Invoke OrchestratorAgent (which coordinates everything)
                # ============================================================
                logger.info(f"[{request_id}] Step 2: Invoking OrchestratorAgent")
                orchestration_output = await self._run_orchestrator_workflow(
                    client,
                    context_output,
                    request_id
                )

                # Calculate total processing time
                processing_time_ms = (time.time() - start_time) * 1000

                # Return successful response
                response = OrchestrationResponse(
                    request_id=request_id,
                    status="success",
                    orchestration_output=orchestration_output,
                    processing_time_ms=processing_time_ms
                )

                logger.info(f"[{request_id}] Orchestration completed successfully. "
                           f"Overall readiness: {orchestration_output.overall_readiness}, "
                           f"Next action: {orchestration_output.next_action}")

                return response

        except AgentInvocationError as e:
            # Expected error - agent call failed
            processing_time_ms = (time.time() - start_time) * 1000
            logger.error(f"[{request_id}] Agent invocation error: {str(e)}")
            
            return OrchestrationResponse(
                request_id=request_id,
                status="failure",
                error_details={"error": str(e), "type": "agent_invocation_error"},
                processing_time_ms=processing_time_ms
            )

        except Exception as e:
            # Unexpected error - log details
            processing_time_ms = (time.time() - start_time) * 1000
            logger.error(f"[{request_id}] Unexpected orchestration error: {str(e)}", 
                        exc_info=True)
            
            return OrchestrationResponse(
                request_id=request_id,
                status="failure",
                error_details={"error": str(e), "type": "orchestration_error"},
                processing_time_ms=processing_time_ms
            )

    async def _run_orchestrator_workflow(
        self,
        client: AgentFrameworkClient,
        context_output: ContextBuildOutput,
        request_id: str
    ) -> OrchestratorOutput:
        """
        Run orchestrator workflow that coordinates readiness agents.
        
        WHAT IT DOES:
        1. Extract readiness inputs from structured context
        2. Invoke THREE readiness agents in PARALLEL:
           - MedicalAgent
           - ClinicalAgent
           - CareAgent
        3. Collect all results
        4. Invoke OrchestratorAgent to aggregate and make final decision
        5. Invoke ExecutionAgent to perform downstream actions
        
        PERFORMANCE NOTE:
        All three readiness agents run concurrently (not sequentially).
        If each takes ~1 second, total is ~1 second (not 3 seconds).
        This is why we use asyncio.gather().
        
        Args:
            client: Agent framework client for invocations
            context_output: Output from ContextBuilder
            request_id: Request tracking ID
            
        Returns:
            OrchestratorOutput with final decision
            
        Raises:
            OrchestrationError if critical agent fails
        """
        try:
            # ================================================================
            # STEP 2.1: Extract readiness inputs from structured context
            # ================================================================
            logger.info(f"[{request_id}] Invoking readiness agents in parallel")

            # Pull the specific inputs for each readiness agent from context
            medical_input = context_output.medical_readiness
            clinical_input = context_output.clinical_readiness
            care_coord_input = context_output.care_coordination_readiness

            # ================================================================
            # STEP 2.2: Invoke all three readiness agents CONCURRENTLY
            # ================================================================
            # asyncio.gather() runs all three tasks in parallel, not sequentially
            # This means if each takes 1 second, total wait is ~1 second (not 3 seconds)
            medical_result, clinical_result, care_coord_result = await asyncio.gather(
                client.invoke_medical_readiness_agent(medical_input),
                client.invoke_clinical_readiness_agent(clinical_input),
                client.invoke_care_coordination_readiness_agent(care_coord_input),
                return_exceptions=False  # Fail if any agent raises exception
            )

            logger.info(f"[{request_id}] Readiness assessments complete. "
                       f"Medical: {medical_result.ready}, "
                       f"Clinical: {clinical_result.ready}, "
                       f"Care Coordination: {care_coord_result.ready}")

            # ================================================================
            # STEP 2.3: Invoke OrchestratorAgent for aggregation
            # ================================================================
            # OrchestratorAgent receives all results and is responsible for:
            # - Aggregating decisions (logical AND)
            # - Tagging blockers with domains
            # - Determining next_action
            # - Invoking ExecutionAgent
            
            logger.info(f"[{request_id}] Invoking OrchestratorAgent for aggregation")

            orchestration_output = await client.invoke_orchestrator_agent(
                context_output,
                medical_result,
                clinical_result,
                care_coord_result
            )

            # ================================================================
            # STEP 2.4: Attach audit log for determinism verification
            # ================================================================
            # Complete call trace shows which agents were invoked, in what order,
            # with what inputs and outputs. This proves determinism.
            orchestration_output.agent_call_trace = client.get_audit_log()

            # ================================================================
            # STEP 2.5: Invoke ExecutionAgent with final summary
            # ================================================================
            # ExecutionAgent handles:
            # - Sending notifications to appropriate teams
            # - Setting up workflows
            # - HITL (human-in-the-loop) routing if needed
            
            logger.info(f"[{request_id}] Invoking ExecutionAgent with orchestration summary")

            execution_result = await client.invoke_execution_agent(
                orchestration_output
            )

            logger.info(f"[{request_id}] ExecutionAgent completed. "
                       f"Result: {execution_result}")

            return orchestration_output

        except AgentInvocationError as e:
            # If any agent call fails, orchestration stops
            logger.error(f"[{request_id}] Critical agent invocation failed: {str(e)}")
            raise OrchestrationError(f"Orchestrator workflow failed: {str(e)}")
        except Exception as e:
            logger.error(f"[{request_id}] Unexpected error in orchestrator workflow: {str(e)}",
                        exc_info=True)
            raise OrchestrationError(f"Orchestrator workflow error: {str(e)}")


# ============================================================================
# CONVENIENCE FUNCTION
# ============================================================================

async def orchestrate_readiness_assessment(
    patient_record: Dict[str, Any],
    foundry_endpoint: str,
    credential: Optional[Any] = None,
    request_id: Optional[str] = None
) -> OrchestrationResponse:
    """
    Convenience function to run complete orchestration workflow in one call.
    
    This is a wrapper that:
    1. Creates OrchestrationRequest from parameters
    2. Creates ReadinessOrchestrator
    3. Runs orchestration
    4. Returns response
    
    Useful for simple use cases where you don't need to reuse the orchestrator.
    
    Args:
        patient_record: Raw patient discharge record from database
        foundry_endpoint: Azure AI Foundry endpoint
        credential: Azure credential (optional)
        request_id: Idempotency key (optional, auto-generated if not provided)
        
    Returns:
        OrchestrationResponse with results or error details
    """
    # Wrap raw data in request model
    request = OrchestrationRequest(
        patient_record=patient_record,
        request_id=request_id or f"orchestration_{datetime.utcnow().timestamp()}"
    )

    # Create orchestrator and run workflow
    orchestrator = ReadinessOrchestrator(foundry_endpoint, credential)
    return await orchestrator.orchestrate(request)
