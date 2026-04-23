"""
Run complete 6-agent orchestration workflow.
Loads patient data from patient_data.json and executes all agents.
"""

import json
import os
from agent_client_new import AgentFrameworkClient
from execution_agent_service import ExecutionAgentService

# Load patient data from JSON file
print("[*] Loading patient data from patient_data.json...")
with open('patient_data.json') as f:
    patient_data = json.load(f)
print(f"    [OK] Loaded patient {patient_data['PatientID']}\n")

# Load Foundry endpoint from local.settings.json
print("[*] Loading Foundry endpoint from local.settings.json...")
with open('local.settings.json') as f:
    settings = json.load(f)
    foundry_endpoint = settings['Values']['FOUNDRY_ENDPOINT']
    # Set environment variables
    for key, value in settings.get('Values', {}).items():
        os.environ[key] = value
print(f"    [OK] Endpoint: {foundry_endpoint}\n")

# Initialize agent client
print("[*] Initializing AgentFrameworkClient...")
try:
    client = AgentFrameworkClient(foundry_endpoint=foundry_endpoint)
    print("    [OK] Client initialized\n")
except Exception as e:
    print(f"    [ERROR] Failed to initialize: {e}\n")
    exit(1)

# ============================================================================
# EXECUTE ALL 6 AGENTS
# ============================================================================

print("=" * 80)
print("ORCHESTRATION WORKFLOW - 6 AGENTS")
print("=" * 80)
print()

# STEP 1: ContextBuilder
print("STEP 1: ContextBuilder Agent")
print("-" * 80)
print("Input (from patient_data.json):")
print(json.dumps(patient_data, indent=2))
print()

try:
    print("[*] Invoking ContextBuilder...")
    raw_response = client._invoke_agent("ContextBuilder", "2", patient_data)
    context_output = json.loads(raw_response)
    print("[OK] ContextBuilder completed\n")
    
    print("Output:")
    print(json.dumps(context_output, indent=2))
    print()
except Exception as e:
    print(f"[ERROR] ContextBuilder failed: {e}\n")
    exit(1)

# STEP 2a: MedicalAgent
print("=" * 80)
print("STEP 2a: MedicalAgent (Parallel)")
print("-" * 80)

try:
    print("[*] Invoking MedicalAgent...")
    raw_response = client._invoke_agent("MedicalAgent", "2", context_output)
    medical_result = json.loads(raw_response)
    print("[OK] MedicalAgent completed\n")
    
    print("Output:")
    print(json.dumps(medical_result, indent=2))
    print()
except Exception as e:
    print(f"[ERROR] MedicalAgent failed: {e}\n")
    exit(1)

# STEP 2b: ClinicalAgent
print("=" * 80)
print("STEP 2b: ClinicalAgent (Parallel)")
print("-" * 80)

try:
    print("[*] Invoking ClinicalAgent...")
    raw_response = client._invoke_agent("ClinicalAgent", "2", context_output)
    clinical_result = json.loads(raw_response)
    print("[OK] ClinicalAgent completed\n")
    
    print("Output:")
    print(json.dumps(clinical_result, indent=2))
    print()
except Exception as e:
    print(f"[ERROR] ClinicalAgent failed: {e}\n")
    exit(1)

# STEP 2c: CareAgent
print("=" * 80)
print("STEP 2c: CareAgent (Parallel)")
print("-" * 80)

try:
    print("[*] Invoking CareAgent...")
    raw_response = client._invoke_agent("CareAgent", "2", context_output)
    care_result = json.loads(raw_response)
    print("[OK] CareAgent completed\n")
    
    print("Output:")
    print(json.dumps(care_result, indent=2))
    print()
except Exception as e:
    print(f"[ERROR] CareAgent failed: {e}\n")
    exit(1)

# STEP 3: OrchestratorAgent
print("=" * 80)
print("STEP 3: OrchestratorAgent (Aggregates all results)")
print("-" * 80)

readiness_results = {
    "medical": medical_result,
    "clinical": clinical_result,
    "care": care_result
}

try:
    print("[*] Invoking OrchestratorAgent...")
    raw_response = client._invoke_agent("OrchestratorAgent", "2", readiness_results)
    orchestrator_result = json.loads(raw_response)
    print("[OK] OrchestratorAgent completed\n")
    
    print("Output (Final Decision):")
    print(json.dumps(orchestrator_result, indent=2))
    print()
except Exception as e:
    print(f"[ERROR] OrchestratorAgent failed: {e}\n")
    exit(1)

# STEP 4: ExecutionAgent - Dispatch approvals via ExecutionAgentService
print("=" * 80)
print("STEP 4: ExecutionAgent (Dispatch approvals to Teams)")
print("-" * 80)

try:
    print("[*] Invoking ExecutionAgent (from Foundry)...")
    raw_response = client._invoke_agent("ExecutionAgent", "2", orchestrator_result)
    
    # Parse response - should be JSON with approvals_dispatched
    try:
        execution_result = json.loads(raw_response)
    except json.JSONDecodeError:
        print("[ERROR] ExecutionAgent did not return valid JSON")
        print(f"Response: {raw_response[:200]}")
        exit(1)
    
    print("[OK] ExecutionAgent returned JSON\n")
    
    # Now dispatch approvals to Teams
    print("[*] Dispatching approvals to Microsoft Teams...")
    approvals = execution_result.get("approvals_dispatched", [])
    patient_id = execution_result.get("patient_id", "Unknown")
    
    if approvals:
        # Create dispatcher service
        teams_service = ExecutionAgentService(
            webhook_url=os.getenv("TEAMS_WEBHOOK_URL")
        )
        
        # Dispatch each approval to Teams
        for approval in approvals:
            domain = approval.get("domain")
            approver_email = approval.get("approver_email")
            
            # Get next_actions for this domain to build dispatch payload
            for action in orchestrator_result.get("next_actions", []):
                if action.get("domain") == domain:
                    approval_payload = {
                        "patient_id": patient_id,
                        "domain": domain,
                        "action": action.get("action"),
                        "reason": action.get("reason"),
                        "approver_email": approver_email,
                        "correlation_id": f"{patient_id}_{domain}"
                    }
                    
                    # Send to Teams
                    teams_service._send_teams_approval(approval_payload)
                    break
        
        print(f"[OK] Dispatched {len(approvals)} approval(s) to Teams\n")
    else:
        print("[INFO] No approvals to dispatch\n")
    
    print("Output:")
    print(json.dumps(execution_result, indent=2))
    print()
except Exception as e:
    print(f"[ERROR] ExecutionAgent or Teams dispatch failed: {e}\n")
    import traceback
    traceback.print_exc()
    exit(1)

# SUMMARY
print("=" * 80)
print("ORCHESTRATION COMPLETE")
print("=" * 80)
print()
print("[OK] STEP 1: ContextBuilder - Structured patient data")
print("[OK] STEP 2a: MedicalAgent - Assessed medical readiness")
print("[OK] STEP 2b: ClinicalAgent - Assessed clinical readiness")
print("[OK] STEP 2c: CareAgent - Assessed care coordination readiness")
print("[OK] STEP 3: OrchestratorAgent - Made final discharge decision")
print("[OK] STEP 4: ExecutionAgent - Executed discharge plan")
print()
print("All 6 agents executed successfully!")
print()
