#!/usr/bin/env bash
# One-time Azure setup. Run it in Azure Cloud Shell (Bash), which already has
# the az CLI and Terraform and is signed in as you.
#
#   ./scripts/bootstrap-azure.sh <github-owner>/<repo> [azure-region]
#   ./scripts/bootstrap-azure.sh my-user/ai-cost-tracker centralindia
#
# What it creates (safe to re-run):
#   - rg-aicost            resource group for the app (Terraform fills it)
#   - rg-aicost-tfstate    storage account that holds Terraform state
#   - "github-aicost"      Entra ID app that GitHub Actions signs in as, with
#                          OIDC (no passwords or client secrets anywhere)
# Permissions given to GitHub Actions: Contributor on rg-aicost only, plus
# blob access on the state storage account. Nothing at subscription level.
set -euo pipefail

GITHUB_REPO="${1:?usage: $0 <github-owner>/<repo> [azure-region]}"
LOCATION="${2:-centralindia}"
PREFIX="${PREFIX:-aicost}"

APP_RG="rg-${PREFIX}"
STATE_RG="rg-${PREFIX}-tfstate"
STATE_CONTAINER="tfstate"
SUB_ID="$(az account show --query id -o tsv)"
TENANT_ID="$(az account show --query tenantId -o tsv)"
# Storage names are global: add a stable hash of the subscription id.
STATE_SA="${PREFIX}tf$(printf '%s' "$SUB_ID" | sha1sum | cut -c1-8)"

echo "Subscription: $(az account show --query name -o tsv) ($SUB_ID)"
echo "GitHub repo:  $GITHUB_REPO   Region: $LOCATION"
echo

echo "==> Registering resource providers (first time can take a few minutes)"
for ns in Microsoft.App Microsoft.OperationalInsights Microsoft.DBforPostgreSQL \
          Microsoft.Storage Microsoft.Consumption; do
  az provider register --namespace "$ns" --wait -o none
done

echo "==> Resource groups"
az group create -n "$APP_RG" -l "$LOCATION" -o none
az group create -n "$STATE_RG" -l "$LOCATION" -o none
APP_RG_ID="$(az group show -n "$APP_RG" --query id -o tsv)"

echo "==> Terraform state storage: $STATE_SA"
if ! az storage account show -n "$STATE_SA" -g "$STATE_RG" -o none 2>/dev/null; then
  az storage account create -n "$STATE_SA" -g "$STATE_RG" -l "$LOCATION" \
    --sku Standard_LRS --kind StorageV2 --min-tls-version TLS1_2 \
    --allow-blob-public-access false --allow-shared-key-access false -o none
fi
SA_ID="$(az storage account show -n "$STATE_SA" -g "$STATE_RG" --query id -o tsv)"

# You (for running Terraform by hand) can read/write state blobs.
ME="$(az ad signed-in-user show --query id -o tsv)"
az role assignment create --assignee-object-id "$ME" --assignee-principal-type User \
  --role "Storage Blob Data Contributor" --scope "$SA_ID" -o none

echo "    waiting for the role assignment to take effect..."
for i in $(seq 1 20); do
  if az storage container create --name "$STATE_CONTAINER" --account-name "$STATE_SA" \
       --auth-mode login -o none 2>/dev/null; then
    break
  fi
  [ "$i" -eq 20 ] && { echo "Could not create the state container; re-run the script."; exit 1; }
  sleep 15
done

echo "==> GitHub Actions identity (OIDC)"
APP_NAME="github-${PREFIX}"
CLIENT_ID="$(az ad app list --display-name "$APP_NAME" --query '[0].appId' -o tsv)"
if [ -z "$CLIENT_ID" ]; then
  CLIENT_ID="$(az ad app create --display-name "$APP_NAME" --query appId -o tsv)"
fi
SP_ID="$(az ad sp show --id "$CLIENT_ID" --query id -o tsv 2>/dev/null || true)"
if [ -z "$SP_ID" ]; then
  SP_ID="$(az ad sp create --id "$CLIENT_ID" --query id -o tsv)"
fi

add_federated_credential() {
  local name="$1" subject="$2"
  if [ -z "$(az ad app federated-credential list --id "$CLIENT_ID" --query "[?name=='$name'].name" -o tsv)" ]; then
    az ad app federated-credential create --id "$CLIENT_ID" -o none --parameters "{
      \"name\": \"$name\",
      \"issuer\": \"https://token.actions.githubusercontent.com\",
      \"subject\": \"$subject\",
      \"audiences\": [\"api://AzureADTokenExchange\"]
    }"
  fi
}
# Deploys and terraform apply run in the GitHub environment "production";
# terraform plan runs on pull requests.
add_federated_credential "github-production"   "repo:${GITHUB_REPO}:environment:production"
add_federated_credential "github-pull-request" "repo:${GITHUB_REPO}:pull_request"

echo "==> Role assignments for GitHub Actions"
az role assignment create --assignee-object-id "$SP_ID" --assignee-principal-type ServicePrincipal \
  --role "Contributor" --scope "$APP_RG_ID" -o none
az role assignment create --assignee-object-id "$SP_ID" --assignee-principal-type ServicePrincipal \
  --role "Storage Blob Data Contributor" --scope "$SA_ID" -o none

cat > infra/terraform/backend.hcl 2>/dev/null <<EOF || true
resource_group_name  = "$STATE_RG"
storage_account_name = "$STATE_SA"
container_name       = "$STATE_CONTAINER"
key                  = "prod.terraform.tfstate"
use_azuread_auth     = true
EOF

cat <<EOF

Done. In GitHub: Settings > Secrets and variables > Actions > Variables tab,
add these repository variables:

  AZURE_CLIENT_ID          $CLIENT_ID
  AZURE_TENANT_ID          $TENANT_ID
  AZURE_SUBSCRIPTION_ID    $SUB_ID
  TFSTATE_RESOURCE_GROUP   $STATE_RG
  TFSTATE_STORAGE_ACCOUNT  $STATE_SA

(These are identifiers, not secrets: OIDC means there is no password to leak.)
Then continue with step 4 of the README.
EOF
