import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Template

from stacks.auth_stack import AuthStack


@pytest.fixture(scope="module")
def template() -> Template:
    return Template.from_stack(AuthStack(cdk.App(), "TestAuth"))

def test_users_sign_in_with_a_verified_email(template: Template) -> None:
    template.has_resource_properties(
        "AWS::Cognito::UserPool",
        {"UsernameAttributes": ["email"], "AutoVerifiedAttributes": ["email"]},
    )
    
def test_client_is_public_and_hides_which_users_exist(template: Template) -> None:
    template.has_resource_properties(
        "AWS::Cognito::UserPoolClient",
        {"GenerateSecret": False, "PreventUserExistenceErrors": "ENABLED"}
    )
    
def test_pool_is_deleted_with_the_stack(template: Template) -> None:
    template.has_resource(
        "AWS::Cognito::UserPool",
        {"DeletionPolicy": "Delete"}
    )
    
def test_password_policy(template: Template) -> None:
    template.has_resource_properties(
        "AWS::Cognito::UserPool",
        {"Policies": {"PasswordPolicy": {
            "RequireLowercase": False, 
            "MinimumLength": 15, 
            "RequireUppercase": False, 
            "RequireNumbers": True,
            "RequireSymbols": True,
            }}}
    )