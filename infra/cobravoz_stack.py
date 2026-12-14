"""AWS CDK stack for CobraVoz (API Gateway + Lambda Python + DynamoDB)."""

from __future__ import annotations

import os
from pathlib import Path

from aws_cdk import (
    CfnOutput,
    Duration,
    RemovalPolicy,
    Stack,
    aws_apigatewayv2 as apigwv2,
    aws_apigatewayv2_integrations as integrations,
    aws_dynamodb as dynamodb,
    aws_lambda as _lambda,
)
from constructs import Construct

ROOT_DIR = Path(__file__).resolve().parent.parent
BUILD_DIR = Path(__file__).resolve().parent / ".lambda_build"


def _load_dotenv_values() -> dict[str, str]:
    env_path = ROOT_DIR / ".env"
    values: dict[str, str] = {}
    if not env_path.exists():
        return values
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


class CobraVozStack(Stack):
    """Deploys DynamoDB tables, Python Lambda API, and API Gateway HTTP API."""

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        dotenv_vals = _load_dotenv_values()

        def cfg(key: str, default: str = "") -> str:
            return os.environ.get(key) or dotenv_vals.get(key) or default

        cobros_table = dynamodb.Table(
            self,
            "CobrosTable",
            partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,
        )
        cobros_table.add_global_secondary_index(
            index_name="codi_qr_id-index",
            partition_key=dynamodb.Attribute(
                name="codi_qr_id", type=dynamodb.AttributeType.STRING
            ),
        )
        cobros_table.add_global_secondary_index(
            index_name="external_ref-index",
            partition_key=dynamodb.Attribute(
                name="external_ref", type=dynamodb.AttributeType.STRING
            ),
        )

        citas_table = dynamodb.Table(
            self,
            "CitasTable",
            partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,
        )
        citas_table.add_global_secondary_index(
            index_name="codi_qr_id-index",
            partition_key=dynamodb.Attribute(
                name="codi_qr_id", type=dynamodb.AttributeType.STRING
            ),
        )

        tienda_cobros_table = dynamodb.Table(
            self,
            "TiendaCobrosTable",
            partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,
        )
        tienda_cobros_table.add_global_secondary_index(
            index_name="codi_qr_id-index",
            partition_key=dynamodb.Attribute(
                name="codi_qr_id", type=dynamodb.AttributeType.STRING
            ),
        )
        tienda_cobros_table.add_global_secondary_index(
            index_name="external_ref-index",
            partition_key=dynamodb.Attribute(
                name="external_ref", type=dynamodb.AttributeType.STRING
            ),
        )

        api_fn = _lambda.Function(
            self,
            "CobraVozApiFunction",
            runtime=_lambda.Runtime.PYTHON_3_12,
            handler="app.lambda_handler.handler",
            code=_lambda.Code.from_asset(str(BUILD_DIR)),
            memory_size=512,
            timeout=Duration.seconds(30),
            environment={
                "DYNAMODB_COBROS_TABLE": cobros_table.table_name,
                "DYNAMODB_CITAS_TABLE": citas_table.table_name,
                "DYNAMODB_TIENDA_COBROS_TABLE": tienda_cobros_table.table_name,
                "PEY_API_KEY": cfg("PEY_API_KEY"),
                "PEY_API_BASE_URL": cfg("PEY_API_BASE_URL", "https://api.pey.mx"),
                "PEY_WEBHOOK_SECRET": cfg("PEY_WEBHOOK_SECRET"),
                "GEMINI_API_KEY": cfg("GEMINI_API_KEY"),
                "GEMINI_LIVE_MODEL": cfg(
                    "GEMINI_LIVE_MODEL",
                    "gemini-2.5-flash-native-audio-preview-12-2025",
                ),
                "GEMINI_TEXT_MODEL": cfg("GEMINI_TEXT_MODEL", "gemini-2.5-flash"),
                "WOOCOMMERCE_WEBHOOK_URL": cfg("WOOCOMMERCE_WEBHOOK_URL"),
                "WOOCOMMERCE_WEBHOOK_SECRET": cfg("WOOCOMMERCE_WEBHOOK_SECRET"),
                "WOOCOMMERCE_API_TOKEN": cfg("WOOCOMMERCE_API_TOKEN"),
            },
        )

        cobros_table.grant_read_write_data(api_fn)
        citas_table.grant_read_write_data(api_fn)
        tienda_cobros_table.grant_read_write_data(api_fn)

        http_api = apigwv2.HttpApi(
            self,
            "CobraVozHttpApi",
            default_integration=integrations.HttpLambdaIntegration(
                "CobraVozLambdaIntegration", api_fn
            ),
        )

        CfnOutput(self, "ApiUrl", value=http_api.api_endpoint)
        CfnOutput(self, "WebhookUrl", value=f"{http_api.api_endpoint}/webhooks/pey")
        CfnOutput(self, "CobrosTableName", value=cobros_table.table_name)
        CfnOutput(self, "CitasTableName", value=citas_table.table_name)
        CfnOutput(self, "TiendaCobrosTableName", value=tienda_cobros_table.table_name)
