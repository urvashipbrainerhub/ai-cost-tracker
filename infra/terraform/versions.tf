terraform {
  required_version = ">= 1.6"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # Remote state in the Azure Storage account made by scripts/bootstrap-azure.sh.
  # Values come from backend.hcl:  terraform init -backend-config=backend.hcl
  backend "azurerm" {}
}

provider "azurerm" {
  features {}
  # The bootstrap script registers the providers we need, so the CI identity
  # only needs Contributor on one resource group (least privilege).
  resource_provider_registrations = "none"
}
