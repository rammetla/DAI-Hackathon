"""
Test connecting to existing ContextBuilder agent using Azure AI Projects SDK.
Uses the responses.create approach with agent_reference.

NOTE: This test disables SSL verification for testing purposes only.
In production, use proper certificate validation!
"""

import os
import json
import ssl
import warnings
import urllib3
from azure.identity import DefaultAzureCredential
from azure.ai.projects import AIProjectClient

# Disable SSL warnings and verification for testing
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Monkey-patch ssl module to not verify certificates
_orig_https_context = ssl.create_default_context

def _patched_https_context(*args, **kwargs):
    context = _orig_https_context(*args, **kwargs)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context

ssl.create_default_context = _patched_https_context

# Load settings from local.settings.json
print("[*] Loading settings from local.settings.json...")
with open('local.settings.json', 'r') as f:
    settings = json.load(f)
    foundry_endpoint = settings['Values']['FOUNDRY_ENDPOINT']
    for key, value in settings.get('Values', {}).items():
        os.environ[key] = value

print(f"    Endpoint: {foundry_endpoint}\n")

try:
    print("[*] Connecting to Azure AI Foundry...")
    project_client = AIProjectClient(
        endpoint=foundry_endpoint,
        credential=DefaultAzureCredential(),
    )
    print("    [OK] Connected to Foundry\n")

    print("[*] Obtaining client for agent invocation...")
    openai_client = project_client.get_openai_client()
    print("    [OK] Ready to invoke existing agents (SSL verification disabled)\n")

    print("[*] Invoking EXISTING ContextBuilder agent in Foundry...")
    
    # Call the ContextBuilder agent
    my_agent = "ContextBuilder"
    my_version = "2"  # Agent version
    
    response = openai_client.responses.create(
        input=[{
            "role": "user", 
            "content": json.dumps({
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
            })
        }],
        extra_body={
            "agent_reference": {
                "name": my_agent,
                "version": my_version,
                "type": "agent_reference"
            }
        },
    )
    
    print("    [OK] Agent response received\n")
    print("[SUCCESS] Agent Response Output:")
    print("=" * 70)
    print(response.output_text)
    print("=" * 70)

except Exception as e:
    print(f"\n[ERROR] {type(e).__name__}: {e}")
    import traceback
    traceback.print_exc()

print("\n[DONE] Test complete\n")
