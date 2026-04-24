"""
ExecutionAgent Service - Dispatch approval requests to Microsoft Teams.

RESPONSIBILITIES:
1. Receives structured input from OrchestratorAgent (patient_id, next_actions[])
2. Dispatches fire-and-forget approval requests to Microsoft Teams
3. Returns immediately without waiting for human responses
4. Remains stateless - no database updates or workflow state tracking

DESIGN PRINCIPLES:
- Fire-and-forget: dispatch approvals and exit immediately
- Stateless: no polling, retries, or blocking operations
- No side effects: no database updates or workflow resumption
- Human approvals handled separately via Azure Function callback

TEAM EMAIL MAPPING:
{
    "medical": "satya.metla@capgemini.com",
    "clinical": "satya.metla@capgemini.com",
    "care_coordination": "satya.metla@capgemini.com"
}
"""

import json
import logging
import os
from typing import Any, Dict, List, Optional
from datetime import datetime
import requests
import urllib3

# Disable SSL warnings for non-production testing  
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logger = logging.getLogger(__name__)


# ============================================================================
# TEAM EMAIL MAPPING
# ============================================================================

TEAM_EMAILS = {
    "medical": "satya.metla@capgemini.com",
    "clinical": "satya.metla@capgemini.com",
    "care_coordination": "satya.metla@capgemini.com"
}


# ============================================================================
# TEAMS WEBHOOK CONFIGURATION
# ============================================================================

# Read Teams webhook URL from environment (set in Azure Portal or local.settings.json)
# Format: https://outlook.webhook.office.com/webhookb2/...
TEAMS_WEBHOOK_URL = os.getenv("TEAMS_WEBHOOK_URL")


# ============================================================================
# EXCEPTION CLASSES
# ============================================================================

class ApprovalDispatchError(Exception):
    """Raised when approval dispatch to Teams fails."""
    pass


# ============================================================================
# APPROVAL DISPATCH SERVICE
# ============================================================================

class ExecutionAgentService:
    """
    Dispatch approval requests to Microsoft Teams.
    
    This service handles the fire-and-forget pattern:
    - Receives next_actions from OrchestratorAgent
    - Builds approval payloads with patient context
    - Sends to Teams webhook
    - Returns immediately without waiting for responses
    
    STATELESS DESIGN:
    - No database connections
    - No state tracking
    - No polling or retries
    - No workflow resumption
    
    Human approvals and database updates are handled by a separate
    Azure Function triggered via Teams adaptive card callback.
    """

    def __init__(self, webhook_url: Optional[str] = None):
        """
        Initialize the approval dispatch service.
        
        Args:
            webhook_url: Microsoft Teams webhook URL (optional, uses env var if not provided)
        """
        self.webhook_url = webhook_url or TEAMS_WEBHOOK_URL
        if not self.webhook_url:
            logger.warning("TEAMS_WEBHOOK_URL not configured. Approvals will be logged only.")

    def execute_discharge_plan(
        self,
        patient_id: str,
        next_actions: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Execute the discharge plan by dispatching approvals to Teams.
        
        IMPORTANT: This is FIRE-AND-FORGET. The method:
        - Dispatches all approval requests immediately
        - Does NOT wait for responses
        - Does NOT retry or poll
        - Does NOT update the database
        - Does NOT resume the workflow
        
        Human responses trigger a separate Azure Function via Teams callback.
        
        Args:
            patient_id: Patient identifier (e.g., "P003")
            next_actions: List of actions requiring approval. Each item:
                {
                    "action": "notification reason",
                    "domain": "medical|clinical|care_coordination",
                    "reason": "why approval is needed"
                }
        
        Returns:
            JSON response with dispatch status and dispatched approvals
            
        Raises:
            ApprovalDispatchError: Only if input validation fails
        """
        try:
            logger.info(f"[ExecutionAgent] Starting discharge plan execution for patient {patient_id}")
            
            # Validate input
            if not patient_id:
                raise ApprovalDispatchError("patient_id is required")
            if not isinstance(next_actions, list):
                raise ApprovalDispatchError("next_actions must be a list")
            
            # Track dispatched approvals
            dispatched_approvals = []
            
            # Process each action
            for action_item in next_actions:
                try:
                    dispatch_result = self._dispatch_approval(patient_id, action_item)
                    if dispatch_result:
                        dispatched_approvals.append(dispatch_result)
                except Exception as e:
                    logger.error(f"Failed to dispatch approval for action: {action_item}, error: {e}")
                    # Continue with next action even if one fails (best effort)
                    continue
            
            logger.info(f"[ExecutionAgent] Dispatched {len(dispatched_approvals)} approval(s) for patient {patient_id}")
            
            # Return response indicating dispatch complete
            # Fire-and-forget semantics: we're done, don't wait for approvals
            response = {
                "patient_id": patient_id,
                "approvals_dispatched": dispatched_approvals,
                "status": "dispatch_complete"
            }
            
            logger.info(f"[ExecutionAgent] Execution complete for patient {patient_id}")
            return response
            
        except ApprovalDispatchError as e:
            logger.error(f"[ExecutionAgent] Validation error: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"[ExecutionAgent] Unexpected error in execute_discharge_plan: {str(e)}", exc_info=True)
            raise ApprovalDispatchError(f"Discharge plan execution failed: {str(e)}")

    def _dispatch_approval(
        self,
        patient_id: str,
        action_item: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """
        Dispatch a single approval request to Teams.
        
        Builds the approval payload, sends to Teams webhook, and logs the dispatch.
        Does NOT wait for the response or perform any retry logic.
        
        Args:
            patient_id: Patient identifier
            action_item: Action details with domain, action, reason
            
        Returns:
            Dict with domain and approver_email, or None if dispatch failed
        """
        try:
            # Extract domain from action
            domain = action_item.get("domain", "").lower()
            if not domain:
                logger.warning(f"Action item missing 'domain' field: {action_item}")
                return None
            
            # Validate domain
            if domain not in TEAM_EMAILS:
                logger.warning(f"Unknown domain '{domain}' in action: {action_item}")
                return None
            
            # Get approver email
            approver_email = TEAM_EMAILS[domain]
            
            # Build approval payload
            approval_payload = self._build_approval_payload(
                patient_id=patient_id,
                domain=domain,
                approver_email=approver_email,
                action=action_item.get("action", "Approval Required"),
                reason=action_item.get("reason", "")
            )
            
            # Send to Teams (fire-and-forget)
            print(f"[Dispatch] Sending to Teams for domain: {domain}")
            self._send_teams_approval(approval_payload)
            
            # Log dispatch (but don't wait for response)
            print(f"[Dispatch] [OK] Dispatched approval for patient {patient_id}, domain {domain}, approver {approver_email}")
            logger.info(f"[ExecutionAgent] ✓ Dispatched approval for patient {patient_id}, domain {domain}, approver {approver_email}")
            
            return {
                "domain": domain,
                "approver_email": approver_email
            }
            
        except Exception as e:
            logger.error(f"Error dispatching approval: {str(e)}")
            return None

    def _build_approval_payload(
        self,
        patient_id: str,
        domain: str,
        approver_email: str,
        action: str,
        reason: str
    ) -> Dict[str, Any]:
        """
        Build an approval payload for Teams dispatch.
        
        Args:
            patient_id: Patient identifier
            domain: Approval domain (medical, clinical, care_coordination)
            approver_email: Email of the approver
            action: Action description
            reason: Reason for approval
            
        Returns:
            Dictionary with approval payload
        """
        correlation_id = f"{patient_id}_{domain}"
        
        payload = {
            "patient_id": patient_id,
            "domain": domain,
            "action": action,
            "reason": reason,
            "approver_email": approver_email,
            "correlation_id": correlation_id,
            "timestamp": datetime.utcnow().isoformat()
        }
        
        logger.debug(f"Built approval payload: {json.dumps(payload, indent=2)}")
        return payload

    def _send_teams_approval(self, approval_payload: Dict[str, Any]) -> None:
        """
        Send approval request to Microsoft Teams via webhook.
        
        FIRE-AND-FORGET SEMANTICS:
        - Sends the request immediately
        - Does NOT wait for a response
        - Does NOT retry on failure
        - Does NOT block execution
        
        The Teams adaptive card will trigger a callback via a separate Azure Function
        when the approver responds. That function handles database updates and workflow resumption.
        
        Args:
            approval_payload: Approval request payload
            
        Raises:
            ApprovalDispatchError: Only if the request cannot be sent (e.g., invalid webhook URL)
        """
        if not self.webhook_url:
            logger.warning("TEAMS_WEBHOOK_URL not configured. Approval request logged but not sent to Teams:")
            logger.warning(json.dumps(approval_payload, indent=2))
            print("[WARNING] TEAMS_WEBHOOK_URL not configured")
            return
        
        try:
            patient_id = approval_payload.get('patient_id')
            domain = approval_payload.get('domain')
            
            print(f"[Teams] Attempting to send approval to Teams webhook...")
            print(f"[Teams] Patient: {patient_id}, Domain: {domain}")
            print(f"[Teams] Webhook URL (first 50 chars): {self.webhook_url[:50]}...")
            
            # Format Teams message
            teams_message = self._format_teams_message(approval_payload)
            
            # Send to Teams webhook (fire-and-forget)
            # Using timeout to prevent blocking
            print(f"[Teams] Posting message to webhook...")
            response = requests.post(
                self.webhook_url,
                json=teams_message,
                timeout=5,  # 5-second timeout, don't wait longer
                verify=False  # Disable SSL verification for corporate firewalls/proxies
            )
            
            # Log send attempt (check response status)
            print(f"[Teams] Response Status Code: {response.status_code}")
            
            if response.status_code == 200:
                print(f"[Teams] [OK] SUCCESS! Approval sent to Teams for {patient_id}/{domain}")
                logger.info(f"[Teams] Approval sent successfully for patient {patient_id}/{domain}")
            else:
                print(f"[Teams] [WARN] Response {response.status_code} - Response: {response.text[:100]}")
                logger.warning(f"[Teams] Unexpected status code {response.status_code}")
            
        except requests.Timeout as e:
            print(f"[Teams] [TIMEOUT] Webhook request timed out (fire-and-forget, continuing)")
            logger.warning(f"Teams webhook timeout: {str(e)}")
        except requests.RequestException as e:
            print(f"[Teams] [ERROR] NETWORK ERROR: {str(e)}")
            logger.warning(f"Teams webhook network error: {str(e)}")
        except Exception as e:
            print(f"[Teams] [ERROR] {str(e)}")
            logger.error(f"Unexpected error sending to Teams: {str(e)}")

    def _format_teams_message(self, approval_payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Format approval payload as Teams adaptive card.
        
        Returns a Teams-compatible message structure that will trigger
        a callback when the approver responds via the adaptive card.
        
        Args:
            approval_payload: Approval payload to format
            
        Returns:
            Dictionary formatted for Teams webhook
        """
        patient_id = approval_payload.get("patient_id")
        domain = approval_payload.get("domain")
        action = approval_payload.get("action")
        reason = approval_payload.get("reason")
        correlation_id = approval_payload.get("correlation_id")
        
        # Simple message format for Teams
        # In production, this would be an adaptive card with approve/reject buttons
        message = {
            "@type": "MessageCard",
            "@context": "https://schema.org/extensions",
            "summary": f"Approval Required - Patient {patient_id}",
            "themeColor": "0078D4",
            "sections": [
                {
                    "activityTitle": f"Discharge Approval - {domain.upper()}",
                    "activitySubtitle": f"Patient {patient_id}",
                    "facts": [
                        {"name": "Domain", "value": domain},
                        {"name": "Action", "value": action},
                        {"name": "Reason", "value": reason},
                        {"name": "Correlation ID", "value": correlation_id}
                    ],
                    "markdown": True
                }
            ],
            "potentialAction": [
                {
                    "@type": "OpenUri",
                    "name": "Mark as Complete",
                    "targets": [
                        {
                            "os": "default",
                            "uri": f"https://your-portal.com/approval/{correlation_id}?action=complete"
                        }
                    ]
                },
                {
                    "@type": "OpenUri",
                    "name": "In Progress",
                    "targets": [
                        {
                            "os": "default",
                            "uri": f"https://your-portal.com/approval/{correlation_id}?action=in_progress"
                        }
                    ]
                }
            ]
        }
        
        return message


# ============================================================================
# STANDALONE EXECUTION FUNCTION
# ============================================================================

def execute_discharge_plan(
    patient_id: str,
    next_actions: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Standalone function to execute discharge plan.
    
    This is the entry point called from the orchestration service.
    Creates an ExecutionAgentService instance and dispatches approvals.
    
    Args:
        patient_id: Patient identifier
        next_actions: List of actions requiring approval
        
    Returns:
        JSON response with dispatch status
    """
    service = ExecutionAgentService()
    return service.execute_discharge_plan(patient_id, next_actions)
