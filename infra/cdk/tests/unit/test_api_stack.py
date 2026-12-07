import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Match, Template

from stacks.api_stack import ApiStack
from stacks.auth_stack import AuthStack
from stacks.db_stack import DbStack

@pytest.fixture(scope="module")
def template() -> Template:
    app = cdk.App()
    db = DbStack(app, "TestDb")
    auth = AuthStack(app, "TestAuth")
    return Template.from_stack(ApiStack(
        app, "TestApi", vpc=db.vpc, cluster=db.cluster,
        user_pool=auth.user_pool, user_pool_client=auth.client,
    ))

def test_lambda_is_a_container_in_the_vpc(template: Template) -> None:
    template.has_resource_properties(
        "AWS::Lambda::Function",
        {
            "PackageType": "Image",
            "Architectures": ["x86_64"],
            "Timeout": 30,
            "VpcConfig": {"SubnetIds": Match.any_value()},
        },
    )
    
def test_one_http_api(template: Template) -> None:
    template.resource_count_is("AWS::ApiGatewayV2::Api", 1)
    
def test_logs_expire_and_are_destroyed(template: Template) -> None:
    template.has_resource_properties("AWS::Logs::LogGroup", {"RetentionInDays": 7})
    template.has_resource("AWS::Logs::LogGroup", {"DeletionPolicy": "Delete"})
    
def test_lambda_can_reach_db_and_only_as_budgeting_app(template: Template) -> None:
    template.has_resource_properties(
        "AWS::EC2::SecurityGroupIngress",
        {"Description": "Lambda API to Aurora", "SourceSecurityGroupId": Match.any_value()}
    )
    template.has_resource_properties(
        "AWS::IAM::Policy",
        {"PolicyDocument": {"Statement": Match.array_with([Match.object_like({"Action": "rds-db:connect"})])}}
    )
    
def test_migrations_run_before_api_updates(template: Template) -> None:
    template.has_resource_properties(
        "AWS::Lambda::Function", {"ImageConfig": {"Command": ["app.migrate.handler"]}}
    )
    template.resource_count_is("Custom::Trigger", 1)
    template.has_resource("AWS::Lambda::Function", {"DependsOn": Match.array_with(["Migrate"])})
    
def test_every_route_needs_a_cognito_jwt_except_health(template: Template) -> None:
    template.has_resource_properties(
        "AWS::ApiGatewayV2::Authorizer",
        {"AuthorizerType": "JWT", "JwtConfiguration": {"Audience": [Match.any_value()], "Issuer": Match.any_value()}},
    )
    template.has_resource_properties("AWS::ApiGatewayV2::Route", {"RouteKey": "$default", "AuthorizationType": "JWT"})
    template.has_resource_properties("AWS::ApiGatewayV2::Route", {"RouteKey": "GET /health", "AuthorizationType": "NONE"})