# 5CC Mutations Function App

This repository contains the Azure Functions v2 HTTP API for serving current and historical mutation data. It validates incoming API keys, reads records from PocketBase, and returns a simplified JSON payload for apps, websites, and other consumers.

This repo contains the **Azure Function only**. It does **not** provision, manage, or seed the PocketBase backend that stores the data.

## What this app does

- Exposes HTTP endpoints for current and historical mutation data.
- Validates callers using an `x-api-key` header.
- Reads API keys and mutation records from PocketBase.
- Maps PocketBase records into a stable JSON response shape.

## Architecture

1. A client calls one of the HTTP endpoints.
2. The function validates the supplied `x-api-key` against a PocketBase collection.
3. The function fetches mutation records from PocketBase.
4. The records are transformed and returned as JSON.

## External systems you must provide

This project will not work on its own. You must provide:

- A PocketBase instance that stores API keys and mutation data.
- A storage account for Azure Functions, or Azurite for local development.
- Azure Function App hosting if you want to deploy it to Azure.

PocketBase provisioning, schema creation, data loading, and ongoing administration are **not handled in this repository**.

## Required PocketBase data

By default, this app expects these PocketBase collections:

- `mutationapikeys`
- `mutations`

You can override those names with environment variables.

### Expected API key collection

Default collection name: `mutationapikeys`

Expected fields:

- `apikey` - string used to match the incoming `x-api-key` header
- `active` - boolean used to allow or deny access

### Expected mutations collection

Default collection name: `mutations`

Fields consumed by this app include:

- `mutation`
- `expedition`
- `timestamp`
- `promotion`
- `curse`

If your PocketBase schema uses different field names, the function code will need to be updated.

## Endpoints

Azure Functions applies the `/api` prefix by default, so the routes are:

- `GET /api/v2/mutations/current`
  - Returns the most recent 3 mutation records.
- `GET /api/v2/mutations/history`
  - Returns mutation history.
  - Supports `?amount=<number>`
  - Supports `?show_all=true`

All requests must include:

- `x-api-key: <your-api-key>`

### Example response

```json
{
  "expeditions": [
    {
      "expedition": "Garden of Genesis",
      "expedition_id": "DungeonEdengrove00",
      "mutation": "Overgrown",
      "mutation_id": "Nat",
      "promotion": "...",
      "curse": "...",
      "curse_name": "...",
      "timestamp": "2025-10-28 15:00:00"
    }
  ]
}
```

## Runtime requirements

To run this project yourself, you need:

- Python 3.11
- Azure Functions Core Tools v4
- An Azure Storage connection string or local Azurite instance
- A PocketBase instance with the required collections and data

Optional but useful:

- Azure CLI for deploying and managing Azure resources
- `curl` or Postman for testing endpoints

## Required environment variables

The function app expects the following settings.

| Setting | Required | Default | Purpose |
| --- | --- | --- | --- |
| `AzureWebJobsStorage` | Yes | None | Storage connection used by Azure Functions. Locally this can be `UseDevelopmentStorage=true` if Azurite is running. |
| `FUNCTIONS_WORKER_RUNTIME` | Yes | None | Must be `python`. |
| `POCKETBASE_URL` | No | `https://mutations-api.5con.club` | Base URL of the PocketBase instance. |
| `POCKETBASE_SERVICE_TOKEN` | Conditionally | None | Preferred PocketBase auth method. Use this in production if available. |
| `POCKETBASE_ADMIN_EMAIL` | Conditionally | None | Fallback PocketBase admin login if no service token is supplied. |
| `POCKETBASE_ADMIN_PASSWORD` | Conditionally | None | Fallback PocketBase admin password if no service token is supplied. |
| `POCKETBASE_TIMEOUT` | No | `10` | Timeout for PocketBase HTTP requests in seconds. |
| `POCKETBASE_API_KEY_COLLECTION` | No | `mutationapikeys` | PocketBase collection used for API key validation. |
| `POCKETBASE_MUTATIONS_COLLECTION` | No | `mutations` | PocketBase collection used for mutation history. |
| `MUTATION_HISTORY_MAX` | No | `1000` | Maximum records returned when `show_all=true`. |

Authentication note:

- You must provide **either** `POCKETBASE_SERVICE_TOKEN`
- **or both** `POCKETBASE_ADMIN_EMAIL` and `POCKETBASE_ADMIN_PASSWORD`
- You should explicitly set `POCKETBASE_URL` for your own environment instead of relying on the default value

If neither authentication method is configured, PocketBase calls will fail.

## Local development setup

### 1. Clone the repository

```bash
git clone <repo-url>
cd <repo-directory>
```

### 2. Create and activate a virtual environment

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 4. Provide Azure Functions storage locally

Azure Functions still expects a storage setting even for local HTTP development.

Choose one of these options:

- Run Azurite locally and use `AzureWebJobsStorage=UseDevelopmentStorage=true`
- Use a real Azure Storage connection string in `AzureWebJobsStorage`

If you want to use Azurite, install and run it before starting the function host.

Example:

```bash
azurite
```

### 5. Create `local.settings.json`

Create `local.settings.json` in the repository root:

```json
{
  "IsEncrypted": false,
  "Values": {
    "AzureWebJobsStorage": "UseDevelopmentStorage=true",
    "FUNCTIONS_WORKER_RUNTIME": "python",
    "POCKETBASE_URL": "https://your-pocketbase.example.com",
    "POCKETBASE_SERVICE_TOKEN": "your-pocketbase-service-token",
    "POCKETBASE_ADMIN_EMAIL": "",
    "POCKETBASE_ADMIN_PASSWORD": "",
    "POCKETBASE_TIMEOUT": "10",
    "POCKETBASE_API_KEY_COLLECTION": "mutationapikeys",
    "POCKETBASE_MUTATIONS_COLLECTION": "mutations",
    "MUTATION_HISTORY_MAX": "1000"
  }
}
```

Notes:

- `local.settings.json` is already ignored by `.gitignore`.
- If you use `POCKETBASE_SERVICE_TOKEN`, leave the admin email and password blank.
- If you do not use a service token, fill in both admin values.

### 6. Start the function app

```bash
func start
```

The app will usually be available at:

- `http://localhost:7071/api/v2/mutations/current`
- `http://localhost:7071/api/v2/mutations/history`

### 7. Test the endpoints

```bash
curl -H "x-api-key: your-api-key" http://localhost:7071/api/v2/mutations/current
curl -H "x-api-key: your-api-key" "http://localhost:7071/api/v2/mutations/history?amount=10"
curl -H "x-api-key: your-api-key" "http://localhost:7071/api/v2/mutations/history?show_all=true"
```

## Azure deployment setup

If you want to host this in Azure, you need:

- A resource group
- A storage account
- An Azure Function App configured for Python 3.11 and Functions runtime v4
- The application settings listed above

### Option 1: Create Azure resources manually

At a minimum, create:

- An Azure Storage Account
- An Azure Function App using the Python 3.11 runtime

Then configure the Function App application settings with the same values shown in the environment variable table.

### Option 2: Create Azure resources with Azure CLI

Example commands:

```bash
az group create --name <resource-group> --location <region>
az storage account create --name <storage-account> --resource-group <resource-group> --location <region> --sku Standard_LRS
az functionapp create --resource-group <resource-group> --consumption-plan-location <region> --runtime python --runtime-version 3.11 --functions-version 4 --name <function-app-name> --storage-account <storage-account> --os-type Linux
```

Then apply the app settings:

```bash
az functionapp config appsettings set --resource-group <resource-group> --name <function-app-name> --settings FUNCTIONS_WORKER_RUNTIME=python POCKETBASE_URL=https://your-pocketbase.example.com POCKETBASE_SERVICE_TOKEN=your-pocketbase-service-token POCKETBASE_TIMEOUT=10 POCKETBASE_API_KEY_COLLECTION=mutationapikeys POCKETBASE_MUTATIONS_COLLECTION=mutations MUTATION_HISTORY_MAX=1000
```

If you are not using a PocketBase service token, replace that setting with:

- `POCKETBASE_ADMIN_EMAIL`
- `POCKETBASE_ADMIN_PASSWORD`

### Deploy the code

You can deploy with Azure Functions Core Tools:

```bash
func azure functionapp publish <function-app-name>
```

This repository also includes a GitHub Actions workflow in `.github/workflows/main_5ccmutations.yml` for Azure deployment.

If you use that workflow:

- Configure the required publish profile secret in GitHub
- Ensure the workflow trigger branch matches your default branch

## Troubleshooting

- `Invalid or missing API key` means the `x-api-key` header was not supplied or no matching active record exists in PocketBase.
- PocketBase errors usually mean the URL, credentials, token, collection names, or record schema are wrong.
- If `func start` fails early, check `AzureWebJobsStorage` first.
- If local storage is set to `UseDevelopmentStorage=true`, make sure Azurite is actually running.

## Summary

This repository gives you the Azure Functions API layer for mutation data. To run it successfully, you must also provide:

- A working PocketBase instance with the expected collections and fields
- Valid PocketBase credentials or service token
- Azure Functions runtime configuration and storage settings
