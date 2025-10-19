from typing import Any
from aws_cdk import (
    aws_eks as eks,
    aws_ec2 as ec2,
    aws_iam as iam,
    aws_ssm as ssm,
    aws_autoscaling as autoscaling,
    Stack,
    Tags,
)
from constructs import Construct
from aws_cdk.lambda_layer_kubectl_v24 import KubectlV24Layer


class EksCluster(Stack):
    config: dict[str, Any]
    cluster: eks.Cluster

    def __init__(
        self, scope: Construct, construct_id: str, config: dict[str, Any], **kwargs
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.config = config
        self.vpc = ec2.Vpc.from_lookup(
            self,
            id="OmnispinVPC",
            vpc_id=config["network"]["vpc_id"],
        )

        self.__create_cluster()
        self.__setup_cas_policy()
        self.store_cluster_info_on_ssm()
        asg = self.__create_jh_auto_scaling_group()
        self.__setup_cas_tags(asg)
        self.__add_cloudwatch_agent_policy(asg)

    def __create_cluster(
        self,
    ) -> None:
        self.cluster = eks.Cluster(
            self,
            "EksCluster",
            cluster_name=self.config["cluster"]["name"],
            endpoint_access=eks.EndpointAccess.PRIVATE,
            alb_controller=eks.AlbControllerOptions(
                version=eks.AlbControllerVersion.V2_6_2,
            ),
            cluster_logging=[
                eks.ClusterLoggingTypes.API,
                eks.ClusterLoggingTypes.AUTHENTICATOR,
                eks.ClusterLoggingTypes.SCHEDULER,
                eks.ClusterLoggingTypes.CONTROLLER_MANAGER,
                eks.ClusterLoggingTypes.AUDIT,
            ],
            version=eks.KubernetesVersion.V1_32,
            kubectl_layer=KubectlV24Layer(self, "kubectl"),
            output_cluster_name=True,
            masters_role=iam.Role(
                self,
                "omnispin-master-role",
                role_name="omnispin-master",
                assumed_by=iam.AnyPrincipal(),
            ),
            default_capacity=0,
            default_capacity_type=eks.DefaultCapacityType.EC2,
            prune=True,
            vpc=self.vpc,
        )

    def __create_jh_auto_scaling_group(self) -> autoscaling.AutoScalingGroup:
        return self.cluster.add_auto_scaling_group_capacity(
            "AutoScaling",
            instance_type=ec2.InstanceType.of(
                ec2.InstanceClass[self.config["cluster"]["jh-asg"]["instance_class"]],
                ec2.InstanceSize[self.config["cluster"]["jh-asg"]["instance_size"]],
            ),
            bootstrap_enabled=True,
            min_capacity=self.config["cluster"]["jh-asg"]["min_capacity"],
            max_capacity=self.config["cluster"]["jh-asg"]["max_capacity"],
            key_name=self.config["cluster"]["jh-asg"]["key_pair"],
            ssm_session_permissions=True,
            block_devices=[
                autoscaling.BlockDevice(
                    device_name="/dev/xvda",
                    volume=autoscaling.BlockDeviceVolume.ebs(
                        volume_size=100,
                        volume_type=autoscaling.EbsDeviceVolumeType.GP3,
                        throughput=125,
                        delete_on_termination=True,
                    ),
                ),
            ],
        )

    def __setup_cas_tags(self, cluster_asg: autoscaling.AutoScalingGroup) -> None:
        # Required for Auto Discovery
        Tags.of(cluster_asg).add(
            key=f"k8s.io/cluster-autoscaler/{self.cluster.cluster_name}",
            value="owned",
            apply_to_launched_instances=True,
        )
        Tags.of(cluster_asg).add(
            key="k8s.io/cluster-autoscaler/enabled",
            value="true",
            apply_to_launched_instances=True,
        )

    def __setup_cas_policy(self) -> None:
        # CAS Policy
        cas_policy = iam.PolicyStatement(
            actions=[
                "autoscaling:DescribeAutoScalingGroups",
                "autoscaling:DescribeAutoScalingInstances",
                "autoscaling:DescribeLaunchConfigurations",
                "autoscaling:DescribeScalingActivities",
                "autoscaling:DescribeTags",
                "ec2:DescribeInstanceTypes",
                "ec2:DescribeLaunchTemplateVersions",
                "autoscaling:SetDesiredCapacity",
                "autoscaling:TerminateInstanceInAutoScalingGroup",
                "ec2:DescribeImages",
                "ec2:GetInstanceTypesFromInstanceRequirements",
                "eks:DescribeNodegroup",
            ],
            resources=["*"],
        )

        # CAS Service Account (Used in Helm)
        _ = self.cluster.add_service_account(
            "ca", namespace="kube-system", name="cluster-autoscaler"
        ).add_to_principal_policy(cas_policy)

    def __add_cloudwatch_agent_policy(
        self, cluster_asg: autoscaling.AutoScalingGroup
    ) -> None:
        cluster_asg.role.add_managed_policy(
            iam.ManagedPolicy.from_aws_managed_policy_name(
                "CloudWatchAgentServerPolicy"
            )
        )

    def store_cluster_info_on_ssm(self) -> None:
        _ = ssm.StringParameter(
            self,
            "ClusterNameParameter",
            parameter_name="/omnispin/eks/cluster/name",
            string_value=self.cluster.cluster_name,
        )

        _ = ssm.StringParameter(
            self,
            "KubectlRole",
            parameter_name="/omnispin/eks/kubectl/role",
            string_value=str(
                self.cluster.admin_role.role_arn,
            ),
        )

        if self.cluster.kubectl_lambda_role:
            _ = ssm.StringParameter(
                self,
                "KubectlLambdaRole",
                parameter_name="/omnispin/eks/kubectl_lambda/role",
                string_value=str(
                    self.cluster.kubectl_lambda_role.role_arn,
                ),
            )

        _ = ssm.StringParameter(
            self,
            "OIDCProvider",
            parameter_name="/omnispin/eks/oidc/arn",
            string_value=str(
                self.cluster.open_id_connect_provider.open_id_connect_provider_arn,
            ),
        )

        _ = ssm.StringParameter(
            self,
            "EKSSecurityGroupId",
            parameter_name="/omnispin/eks/security_group/id",
            string_value=str(
                self.cluster.cluster_security_group_id,
            ),
        )

        _ = ssm.StringParameter(
            self,
            "EKSKubectlSGId",
            parameter_name="/omnispin/eks/kubectl/security_group/id",
            string_value=str(
                self.cluster.cluster_security_group_id,
            ),
        )

        if self.cluster.kubectl_private_subnets:
            _ = ssm.StringParameter(
                self,
                "EKSKubectlPrivateSubnetIds",
                parameter_name="/omnispin/eks/kubectl/private_subnets/ids",
                string_value=",".join(
                    [
                        subnet.subnet_id
                        for subnet in self.cluster.kubectl_private_subnets
                    ]
                ),
            )

        _ = ssm.StringParameter(
            self,
            "ClusterVpcID",
            parameter_name="/omnispin/eks/vpc/id",
            string_value=self.vpc.vpc_id,
        )
