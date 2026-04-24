# DAI Orchestration - Patient Discharge Readiness Assessment

A production-ready **6-agent orchestration system** built with **Azure AI Foundry** and **Microsoft Agent Framework** that automates patient discharge readiness assessment across medical, clinical, and care coordination domains. The system aggregates domain-specific readiness evaluations and dispatches approval notifications to **Microsoft Teams** for downstream action.

---

## 📋 System Overview

### What It Does
- **Assesses patient discharge readiness** across 3 independent domains:
  - **Medical Domain**: Labs finalization, physician clearance, medical orders, clinical notes
  - **Clinical Domain**: Vital signs stability, physical therapy completion
  - **Care Coordination Domain**: Transport arrangement, pharmacy prep, follow-up scheduling, patient education

- **Executes 6 agents in a coordinated workflow**:
  1. **ContextBuilder** - Structures raw patient data into domain-specific inputs
  2. **MedicalAgent** - Evaluates medical readiness (parallel execution)
  3. **ClinicalAgent** - Evaluates clinical readiness (parallel execution)
  4. **CareCoordinationAgent** - Evaluates care coordination readiness (parallel execution)
  5. **OrchestratorAgent** - Aggregates results and determines next actions
  6. **ExecutionAgent** - Dispatches approvals to Microsoft Teams via webhook

- **Dispatches approval notifications** to Teams with detailed blocker information for teams to follow up on

---

## 🏗️ Architecture

### Workflow Diagram
```
Patient Data (patient_data.json)
         ↓
    [ContextBuilder] - Structures raw data
         ↓
    [3 Parallel Readiness Agents]
    ├─→ [MedicalAgent]
    ├─→ [ClinicalAgent]
    └─→ [CareCoordinationAgent]
         ↓
    [OrchestratorAgent] - Aggregates & decides
         ↓
    [ExecutionAgent] - Sends to Foundry
         ↓
    [execution_agent_service] - Dispatches to Teams
         ↓
    Microsoft Teams Approval Cards
```

### Key Design Decisions
- **Parallel execution** of 3 readiness agents for performance
- **Type-safe models** using Pydantic for data validation
- **Fire-and-forget Teams dispatch** with graceful error handling
- **Azure AI Foundry integration** for agent orchestration
- **Azure Identity** for secure authentication
- **SSL verification bypass** for corporate network environments

---

## 📦 Repository Structure

```
DAI-Orchestration/
├── run.py                          # Main orchestration workflow (entry point)
├── agent_client_new.py             # Azure AI Projects SDK client for agent invocation
├── execution_agent_service.py      # Teams webhook dispatch service
├── models.py                       # Pydantic models for type safety
├── local.settings.json             # Configuration (Foundry endpoint, credentials)
├── patient_data.json               # Sample patient data for testing
├── requirements.txt                # Python dependencies
├── test-agent.py                   # Test utilities for agent development
└── README.md                       # This file
```

## Setup

1. Copy `local.settings.template.json` to `local.settings.json`
2. Fill in the placeholders with your Azure credentials:
   - FOUNDRY_ENDPOINT: AI Foundry project endpoint
   - TEAMS_WEBHOOK_URL: Microsoft Teams webhook URL
   - AZURE_CLIENT_ID, AZURE_CLIENT_SECRET, AZURE_TENANT_ID: Azure service principal credentials
   - EventHubConnection: Event Hub connection string

### File Descriptions

| File | Purpose |
|------|---------|
| `run.py` | Main entry point. Orchestrates all 6 agents sequentially and dispatches results to Teams |
| `agent_client_new.py` | Client wrapper for Azure AI Projects SDK. Handles authentication, agent invocation, response parsing |
| `execution_agent_service.py` | Service for sending approval cards to Microsoft Teams via webhook. Includes message formatting |
| `models.py` | Pydantic data models ensuring type safety for agent inputs/outputs |
| `local.settings.json` | Configuration file with Foundry project endpoint and Teams webhook URL |
| `patient_data.json` | Sample patient discharge data for testing the workflow |
| `requirements.txt` | Python package dependencies (Azure SDK, Pydantic, requests) |
| `test-agent.py` | Developer utilities for testing individual agents in Foundry |

---

## 🚀 Quick Start

### Prerequisites
- Python 3.9+
- Azure account with AI Foundry project
- Microsoft Teams workspace with webhook capability
- Foundry agents deployed: ContextBuilder, MedicalAgent, ClinicalAgent, CareCoordinationAgent, OrchestratorAgent, ExecutionAgent

### Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/capgemini/DAI-Orchestration.git
   cd DAI-Orchestration
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure credentials**
   - Edit `local.settings.json`:
     ```json
     {
       "FOUNDRY_ENDPOINT": "https://<your-foundry>.services.ai.azure.com/api/projects/<project-id>",
       "TEAMS_WEBHOOK_URL": "https://<your-org>.webhook.office.com/webhookb2/<webhook-id>"
     }
     ```
   - Ensure `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` are set or `DefaultAzureCredential` is configured

4. **Update patient data** (optional)
   - Edit `patient_data.json` to test with different patient scenarios

### Running the Orchestration

```bash
python run.py
```

**Expected output:**
- Agent execution logs for all 6 agents
- JSON responses from each agent
- Final orchestration decision (overall readiness: true/false)
- Teams dispatch confirmation (HTTP 200 for each approval)

---

## 📊 Sample Output

```
================================================================================
ORCHESTRATION WORKFLOW - 6 AGENTS
================================================================================

STEP 1: ContextBuilder Agent
[OK] ContextBuilder completed

STEP 2a: MedicalAgent (Parallel)
[OK] MedicalAgent completed
Output: ready=true, blockers=[]

STEP 2b: ClinicalAgent (Parallel)
[OK] ClinicalAgent completed
Output: ready=false, blockers=["Physical therapy summary not completed"]

STEP 2c: CareAgent (Parallel)
[OK] CareCoordinationAgent completed
Output: ready=false, blockers=["Transport has not been arranged"]

STEP 3: OrchestratorAgent
[OK] OrchestratorAgent completed
Output: overall_readiness=false, next_actions=[notify_clinical_team, notify_care_coordination]

STEP 4: ExecutionAgent & Teams Dispatch
[*] Invoking ExecutionAgent (from Foundry)...
[OK] ExecutionAgent returned JSON
[*] Dispatching approvals to Microsoft Teams...
[Teams] Response Status Code: 200 (clinical)
[Teams] [OK] SUCCESS! Approval sent to Teams for P003/clinical
[Teams] Response Status Code: 200 (care_coordination)
[Teams] [OK] SUCCESS! Approval sent to Teams for P003/care_coordination
```

---

## 🔧 Configuration

### local.settings.json
Required fields for operation:

```json
{
  "FOUNDRY_ENDPOINT": "https://<region>-<name>.services.ai.azure.com/api/projects/<project-uuid>",
  "TEAMS_WEBHOOK_URL": "https://<org>.webhook.office.com/webhookb2/<webhook-id>",
  "AZURE_TENANT_ID": "<tenant-id>",
  "AZURE_CLIENT_ID": "<client-id>",
  "AZURE_CLIENT_SECRET": "<client-secret>"
}
```

### Environment Variables
- `AZURE_SUBSCRIPTION_ID` - Azure subscription ID
- `AZURE_RESOURCE_GROUP` - Resource group containing AI Foundry project
- `AZURE_PROJECT_NAME` - AI Foundry project name

Or use **DefaultAzureCredential** for local development with `az login`

---

## 📝 API Models

### Input: Patient Data
From `patient_data.json`:
```json
{
  "PatientID": "P003",
  "LabsReady": true,
  "PhysicianClearanceFlag": true,
  "VitalsStable": true,
  "PTSummaryDone": false,
  "TransportReady": false,
  "PharmacyReady": true,
  "FollowupScheduled": true
}
```

### Output: Orchestration Result
```json
{
  "patient_id": "P003",
  "overall_readiness": false,
  "readiness_summary": {
    "medical": true,
    "clinical": false,
    "care_coordination": false
  },
  "blockers": [
    {"domain": "clinical", "message": "Physical therapy summary not completed"},
    {"domain": "care_coordination", "message": "Transport has not been arranged"}
  ],
  "next_actions": [
    {"action": "notify_clinical_team", "domain": "clinical"},
    {"action": "notify_care_coordination", "domain": "care_coordination"}
  ]
}
```

### Teams Message Format
Approval cards are sent as adaptive cards with:
- Patient ID
- Domain (medical/clinical/care_coordination)
- Readiness status
- Blockers list
- Timestamp
- Action buttons (Approve/Reject/More Info)

---

## 🧪 Testing

### Run Individual Agent Test
```bash
python test-agent.py
```

### Validate Against Sample Data
The workflow automatically uses `patient_data.json`. Modify scenarios and re-run:
```bash
python run.py
```

### Debug Agent Responses
Check `agent_client_new.py` for response parsing. Agents return structured JSON that gets validated against Pydantic models in `models.py`.

---

## 🔐 Security Considerations

### Current Implementation
- ✅ Azure Identity for authentication
- ✅ HTTPS for all API calls
- ✅ Pydantic validation on all inputs
- ⚠️ SSL verification disabled for corporate firewalls (development only)

### Production Recommendations
1. **Enable SSL verification** - Update `execution_agent_service.py` to use proper certificates
2. **Add request signing** - Use Azure SDK built-in signing for Teams webhook
3. **Implement audit logging** - Log all agent calls and approvals
4. **Add approval tracking** - Store approval dispatch history in database
5. **Implement secret management** - Use Azure Key Vault instead of `local.settings.json`
6. **Add rate limiting** - Prevent duplicate Team notifications
7. **Implement callback handlers** - Listen for Teams approval responses

---

## 🐛 Troubleshooting

### "ModuleNotFoundError: No module named 'models'"
- Run `pip install -r requirements.txt`
- Ensure `models.py` is in the same directory as `agent_client_new.py`

### ExecutionAgent Returns 404
- Verify agent version is `"2"` in `agent_client_new.py`
- Confirm agent is deployed in Foundry UI
- Check Foundry endpoint in `local.settings.json`

### Teams Webhook Fails (SSL Error)
- This is expected in corporate environments with SSL inspection
- Current code uses `verify=False` to bypass (development only)
- For production: Install corporate certificate bundle or use Key Vault

### Agents Timeout or Return Errors
- Check agent system prompts in Foundry UI
- Verify patient data fields match agent expectations
- Review agent logs in Foundry project monitoring

### No Teams Cards Appearing
- Verify webhook URL is correct and active
- Check Teams channel permissions
- Confirm JSON structure in `execution_agent_service.py`

---

## 📚 Key Concepts

### Readiness Domain
Three independent areas of patient discharge readiness:
- **Medical**: Lab work, physician clearance, medical documentation
- **Clinical**: Vital stability, therapy completion
- **Care Coordination**: Transport, medications, appointments, education

### Agents
Each agent is a deployed AI assistant in Azure Foundry that evaluates specific aspects:
- Input: Structured patient data (from ContextBuilder)
- Output: JSON with `ready` (bool) and `blockers` (list)
- Framework: Microsoft Agent Framework via Azure AI Projects SDK

### Orchestration
Process of coordinating agent responses:
1. Collect individual domain results
2. Apply logical AND (all must be ready)
3. Determine next actions based on blockers
4. Route to appropriate teams

---

## 🚀 Deployment

### Azure Functions Integration
For serverless deployment, create an Azure Function trigger:
```python
import azure.functions as func
from run import execute_orchestration

def orchestration_trigger(req: func.HttpRequest) -> func.HttpResponse:
    patient_data = req.get_json()
    result = execute_orchestration(patient_data)
    return func.HttpResponse(json.dumps(result), status_code=200)
```

### Kubernetes Deployment
Package with Docker:
```dockerfile
FROM python:3.9
WORKDIR /app
COPY . .
RUN pip install -r requirements.txt
CMD ["python", "run.py"]
```

### Local Development
```bash
python run.py
```

---

## 📞 Support & Contributing

### Reporting Issues
- Check troubleshooting section above
- Enable debug logging in `agent_client_new.py`
- Review agent outputs in Foundry UI

### Code Updates
1. Test locally with `python run.py`
2. Validate against test patient scenarios
3. Commit changes with clear messages
4. Update this README if adding new agents

---

## 📄 License
[Add appropriate license]

---

## 👥 Team
Built by Capgemini AI Solutions Team

Last Updated: April 23, 2026
