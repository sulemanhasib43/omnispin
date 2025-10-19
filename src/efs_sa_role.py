from constructs import Construct
from aws_cdk import (
    Stack,
    aws_iam as iam,
    aws_ssm as ssm,
    CfnOutput as Output,
)

from src.cluster_ref import Cluster


class EfsServiceAccountRole(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.cluster = Cluster(self, "EksCluster").cluster

        self.__create_sa_role()
        self.__export_props_to_ssm()

    def __create_sa_role(self):
        if self.cluster is None:
            raise ValueError(
                "Cluster can not be none, need to initialise a cluster reference first"
            )

        service_policy = iam.ManagedPolicy.from_aws_managed_policy_name(
            "service-role/AmazonEFSCSIDriverPolicy"
        )

        oidc_provider_arn = (
            self.cluster.open_id_connect_provider.open_id_connect_provider_arn
        )

        oidc_provider = self.__get_oidc_provider_from_arn(oidc_provider_arn)

        self.efs_service_role = iam.Role(
            self,
            "EfsServiceAccountRole",
            assumed_by=iam.CompositePrincipal(
                iam.FederatedPrincipal(
                    self.cluster.open_id_connect_provider.open_id_connect_provider_arn,
                    conditions={
                        "StringLike": {
                            f"{oidc_provider}:sub": "system:serviceaccount:kube-system:efs-csi-*",
                            f"{oidc_provider}:aud": "sts.amazonaws.com",
                        }
                    },
                    assume_role_action="sts:AssumeRoleWithWebIdentity",
                )
            ),
            managed_policies=[service_policy],
        )

        _ = Output(
            self,
            "EfsSARoleOutput",
            value=self.efs_service_role.role_arn,
        )

    def __get_oidc_provider_from_arn(self, oidc_provider_arn) -> str:
        oidc_provider = ""
        for index, piece in enumerate(oidc_provider_arn.split("/")):
            if index == 0:  # Skip the first piece
                continue
            if index == 1:
                oidc_provider = oidc_provider + piece
            else:
                oidc_provider = oidc_provider + "/" + piece
        return oidc_provider

    def __export_props_to_ssm(self) -> None:
        ssm.StringParameter(
            self,
            "EfsServiceAccountRoleParam",
            parameter_name="/omnispin/efs/service/account/role/arn",
            string_value=self.efs_service_role.role_arn,
        )
