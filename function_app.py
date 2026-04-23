"""
Azure Function App entry point for orchestration workflow.

This module provides the HTTP and Event Hub triggers that:
1. Receive requests (HTTP or events)
2. Validate inputs
3. Invoke orchestration service
4. Return results

Follows Microsoft Agent Framework patterns and Azure Functions best practices.

ENTRY POINTS:
- orchestration_http_trigger: Synchronous HTTP POST for real-time requests
- orchestration_event_trigger: Event Hub trigger for async processing
- health_check: Monitoring endpoint
"""

import azure.functions as func
import json
import logging
import asyncio
import os
from typing import Optional
from datetime import datetime

from azure.identity import DefaultAzureCredential
from orchestration_service import ReadinessOrchestrator, orchestrate_readiness_assessment
from models import OrchestrationRequest, OrchestrationResponse

# ============================================================================
# LOGGING CONFIGURATION
# ============================================================================

# Configure logging with timestamp, module, level, and message
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ============================================================================
# AZURE FUNCTIONS APP INITIALIZATION
# ============================================================================

# Initialize Function App - this is the entry point for all function triggers
app = func.FunctionApp()

# ============================================================================
# ENVIRONMENT CONFIGURATION
# ============================================================================

# Read configuration from environment variables (set in Azure Portal or local.settings.json)
FOUNDRY_ENDPOINT = os.getenv("FOUNDRY_ENDPOINT")  # Azure AI Foundry endpoint URL
AZURE_TENANT_ID = os.getenv("AZURE_TENANT_ID")   # Azure tenant ID
AZURE_CLIENT_ID = os.getenv("AZURE_CLIENT_ID")   # Service principal/app client ID
AZURE_CLIENT_SECRET = os.getenv("AZURE_CLIENT_SECRET")  # Client secret (prefer Key Vault)


def get_credential():
    """
    Get Azure credential for authentication.
    Uses DefaultAzureCredential which automatically handles:
    - Managed Identity (in Azure Functions context) - PREFERRED in production
    - Environment variables (for service principal auth)
    - Azure CLI credentials (for local development)
    - Visual Studio credentials
    - Interactive login as fallback
    
    Returns:
        Azure credential object ready for API authentication
    """
    return DefaultAzureCredential()


# ============================================================================
# HTTP TRIGGER: POST /api/orchestrate
# ============================================================================

@app.function_name("OrchestrationTrigger")
@app.route("orchestrate", methods=["POST"])
async def orchestration_http_trigger(
    req: func.HttpRequest
) -> func.HttpResponse:
    """
    HTTP endpoint to trigger orchestration workflow.
    
    ENDPOINT: POST /api/orchestrate
    
    FUNCTION:
    Receives HTTP requests containing patient data and orchestrates
    readiness assessment by invoking the orchestration service.
    Returns structured JSON response with results or error details.
    
    REQUEST BODY (JSON):
    {
        "patient_record": {
            "patient_id": "P123456",
            "discharge_summary": "...",
            "labs": {...},
            "vitals": {...}
        },
        "request_id": "optional_idempotency_key"
    }
    
    RESPONSE BODY (Success - HTTP 200):
    {
        "request_id": "...",
        "status": "success",
        "orchestration_output": {
            "patient_id": "P123456",
            "overall_readiness": true,
            "readiness_summary": {...},
            "blockers": [],
            "next_action": "proceed_to_final_approval",
            "agent_call_trace": {...}
        },
        "processing_time_ms": 2345.67
    }
    
    RESPONSE BODY (Failure - HTTP 400):
    {
        "request_id": "...",
        "status": "failure",
        "error_details": {
            "error": "Agent invocation failed",
            "type": "agent_invocation_error"
        },
        "processing_time_ms": 65000.0
    }
    """
    logger.info("OrchestrationTrigger HTTP function invoked")

    try:
        # ====================================================================
        # STEP 1: Validate configuration
        # ====================================================================
        
        # Check that required Foundry endpoint is configured
        if not FOUNDRY_ENDPOINT:
            logger.error("FOUNDRY_ENDPOINT environment variable not configured")
            return func.HttpResponse(
                json.dumps({
                    "status": "failure",
                    "error": "FOUNDRY_ENDPOINT not configured"
                }),
                status_code=500,
                mimetype="application/json"
            )

        # ====================================================================
        # STEP 2: Parse and validate HTTP request body
        # ====================================================================
        
        try:
            # Try to parse JSON request body
            req_body = req.get_json()
        except ValueError:
            # Request body is not valid JSON
            logger.error("Invalid JSON in request body")
            return func.HttpResponse(
                json.dumps({
                    "status": "failure",
                    "error": "Invalid JSON in request body"
                }),
                status_code=400,
                mimetype="application/json"
            )

        # ====================================================================
        # STEP 3: Validate request structure matches schema
        # ====================================================================
        
        try:
            # Pydantic model validates that requiredfields are present
            # and data types are correct
            orchestration_request = OrchestrationRequest(**req_body)
        except Exception as e:
            logger.error(f"Invalid request format: {str(e)}")
            return func.HttpResponse(
                json.dumps({
                    "status": "failure",
                    "error": f"Invalid request format: {str(e)}"
                }),
                status_code=400,
                mimetype="application/json"
            )

        # ====================================================================
        # STEP 4: Get Azure credential for agent invocations
        # ====================================================================
        
        credential = get_credential()

        # ====================================================================
        # STEP 5: Run orchestration service
        # ====================================================================
        
        logger.info(f"Running orchestration for request {orchestration_request.request_id}")
        response = await orchestrate_readiness_assessment(
            patient_record=orchestration_request.patient_record,
            foundry_endpoint=FOUNDRY_ENDPOINT,
            credential=credential,
            request_id=orchestration_request.request_id
        )

        # ====================================================================
        # STEP 6: Determine HTTP status code based on orchestration result
        # ====================================================================
        
        # Success (overall readiness decided) = 200
        # Failure (agent error) = 400
        http_status = 200 if response.status == "success" else 400

        # Return response as JSON
        return func.HttpResponse(
            response.model_dump_json(indent=2),  # Serialize Pydantic model to JSON
            status_code=http_status,
            mimetype="application/json"
        )

    except Exception as e:
        # Unexpected error - return 500 Internal Server Error
        logger.error(f"Unexpected error in HTTP trigger: {str(e)}", exc_info=True)
        return func.HttpResponse(
            json.dumps({
                "status": "failure",
                "error": f"Internal server error: {str(e)}"
            }),
            status_code=500,
            mimetype="application/json"
        )


# ============================================================================
# EVENT HUB TRIGGER: readiness-assessment-hub
# ============================================================================

@app.function_name("OrchestrationEventTrigger")
@app.event_hub_message_trigger(
    arg_name="myhub",
    connection="EventHubConnection",  # Connection string from app settings
    consumer_group="$Default"
)
async def orchestration_event_trigger(
    myhub: func.EventHubEvent
) -> None:
    """
    Event Hub trigger for asynchronous orchestration workflow.
    
    TRIGGER SOURCE: Event Hub topic "readiness-assessment-hub"
    
    FUNCTION:
    Receives events from Event Hub, processes them asynchronously,
    and logs results to Application Insights.
    Useful for batch processing from external systems.
    
    EVENT PAYLOAD (JSON string in EventHubEvent):
    {
        "patient_record": { ... raw discharge record ... },
        "request_id": "optional_idempotency_key"
    }
    
    LOGGING:
    Success and failure results are logged to Application Insights.
    Failed events can be routed to dead-letter queue for manual review.
    
    FLOW:
    1. Receive event from Event Hub
    2. Parse JSON payload
    3. Run orchestration
    4. Log results (success or failure)
    5. Failed events can be sent to dead-letter queue
    """
    # Extract event body as string
    event_id = myhub.get_body().decode("utf-8")
    logger.info(f"OrchestrationEventTrigger function invoked for event: {event_id}")

    try:
        # ====================================================================
        # STEP 1: Validate configuration
        # ====================================================================
        
        if not FOUNDRY_ENDPOINT:
            logger.error("FOUNDRY_ENDPOINT environment variable not configured")
            raise ValueError("FOUNDRY_ENDPOINT not configured")

        # ====================================================================
        # STEP 2: Parse event payload as JSON
        # ====================================================================
        
        try:
            # Event body is JSON string, parse to dict
            event_data = json.loads(event_id)
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in event payload: {str(e)}")
            raise

        # ====================================================================
        # STEP 3: Validate event structure matches schema
        # ====================================================================
        
        try:
            orchestration_request = OrchestrationRequest(**event_data)
        except Exception as e:
            logger.error(f"Invalid event format: {str(e)}")
            raise

        # ====================================================================
        # STEP 4: Get Azure credential
        # ====================================================================
        
        credential = get_credential()

        # ====================================================================
        # STEP 5: Run orchestration asynchronously
        # ====================================================================
        
        logger.info(f"Running orchestration for event request {orchestration_request.request_id}")
        response = await orchestrate_readiness_assessment(
            patient_record=orchestration_request.patient_record,
            foundry_endpoint=FOUNDRY_ENDPOINT,
            credential=credential,
            request_id=orchestration_request.request_id
        )

        # ====================================================================
        # STEP 6: Log results
        # ====================================================================
        
        if response.status == "success":
            # Success - log details
            logger.info(
                f"Orchestration completed successfully. "
                f"Patient: {response.orchestration_output.patient_id}, "
                f"Overall readiness: {response.orchestration_output.overall_readiness}, "
                f"Next action: {response.orchestration_output.next_action}"
            )
        else:
            # Failure - log error and raise to trigger dead-letter
            logger.error(
                f"Orchestration failed: {response.error_details}"
            )
            # Raise exception to signal Function Host to move event to dead-letter queue
            # This allows for manual review and retry
            raise Exception(f"Orchestration failed: {response.error_details}")

    except Exception as e:
        # Log error with context
        logger.error(f"Error processing event: {str(e)}", exc_info=True)
        # In production, this exception triggers Event Hub dead-letter queue routing
        # which allows failed events to be reviewed and reprocessed
        raise

# ============================================================================
# HEALTH CHECK ENDPOINT: GET /api/health
# ============================================================================

@app.function_name("HealthCheck")
@app.route("health")
async def health_check(
    req: func.HttpRequest
) -> func.HttpResponse:
    """
    Health check endpoint for monitoring Function App status.
    
    ENDPOINT: GET /api/health
    
    FUNCTION:
    Returns simple JSON indicating:
    - Application is running
    - Configuration is present
    - Current timestamp
    
    Used by monitoring systems (Application Insights, KUDU, etc.) to
    verify Function App is healthy and reachable.
    
    RESPONSE (HTTP 200):
    {
        "status": "healthy",
        "foundry_endpoint_configured": true,
        "timestamp": "2026-04-22T12:34:56.789123"
    }
    """
    return func.HttpResponse(
        json.dumps({
            "status": "healthy",
            "foundry_endpoint_configured": bool(FOUNDRY_ENDPOINT),
            "timestamp": datetime.utcnow().isoformat()
        }),
        status_code=200,
        mimetype="application/json"
    )
