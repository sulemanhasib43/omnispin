from src.utils.ssm_util import get_parameter

from constructs import Construct
from aws_cdk import aws_eks as eks, aws_iam as iam, aws_ec2 as ec2
from aws_cdk.lambda_layer_kubectl_v24 import KubectlV24Layer


class Cluster(Construct):
    __eks_cluster: eks.ICluster | None = None

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

    @property
    def cluster(self):
        if not self.__eks_cluster:
            self.__source_cluster()

        return self.__eks_cluster

    def __source_cluster(self):
        cluster_name = get_parameter("/omnispin/eks/cluster/name")

        if not cluster_name:
            raise ValueError(
                "Cluster name is required to create the cluster reference, couldn't source the name from SSM parameter store"
            )

        kubectl_role = get_parameter("/omnispin/eks/kubectl/role")

        kubectl_lambda_role_arn = get_parameter("/omnispin/eks/kubectl_lambda/role")

        if not kubectl_lambda_role_arn:
            raise ValueError(
                "Kubectl lambda role is required to create the cluster reference, couldn't source the role from SSM parameter store"
            )

        kubectl_lambda_role = iam.Role.from_role_arn(
            self,
            "kubectl_lambda_role",
            kubectl_lambda_role_arn,
        )

        oidc_provider_arn = get_parameter("/omnispin/eks/oidc/arn")

        if not oidc_provider_arn:
            raise ValueError(
                "OIDC provider ARN is required to create the cluster reference, couldn't source the arn from SSM parameter store"
            )

        oidc_provider = eks.OpenIdConnectProvider.from_open_id_connect_provider_arn(
            self,
            "oidc_provider",
            oidc_provider_arn,
        )

        eks_cluster_vpc_id = get_parameter("/omnispin/eks/vpc/id")

        eks_cluster_vpc = ec2.Vpc.from_lookup(
            self,
            "ClusterVpc",
            vpc_id=eks_cluster_vpc_id,
        )

        eks_kubectl_sg_id = get_parameter("/omnispin/eks/kubectl/security_group/id")

        kubectl_private_subnet_ids = get_parameter(
            "/omnispin/eks/kubectl/private_subnets/ids"
        )

        if not kubectl_private_subnet_ids:
            raise ValueError(
                "Private subnet IDs are required to create the cluster reference, couldn't source the subnet IDs from SSM parameter store"
            )

        self.__eks_cluster = eks.Cluster.from_cluster_attributes(
            self,
            "EksCluster",
            cluster_name=cluster_name,
            kubectl_role_arn=kubectl_role,
            open_id_connect_provider=oidc_provider,
            kubectl_security_group_id=eks_kubectl_sg_id,
            kubectl_private_subnet_ids=kubectl_private_subnet_ids.split(","),
            kubectl_lambda_role=kubectl_lambda_role,
            kubectl_layer=KubectlV24Layer(self, "kubectl"),
            vpc=eks_cluster_vpc,
        )
