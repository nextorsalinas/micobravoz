"""CDK app entrypoint for CobraVoz on AWS (us-east-2)."""

from __future__ import annotations

import os

import aws_cdk as cdk

from build_lambda import build
from cobravoz_stack import CobraVozStack

build()

app = cdk.App()
CobraVozStack(
    app,
    "CobraVozStack",
    env=cdk.Environment(
        account=os.environ.get("CDK_DEFAULT_ACCOUNT"),
        region=os.environ.get("CDK_DEFAULT_REGION", "us-east-2"),
    ),
)
app.synth()
