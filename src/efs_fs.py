from constructs import Construct
from aws_cdk import aws_ec2 as ec2, aws_efs as efs, aws_ssm as ssm, RemovalPolicy, Stack

from src.cluster_ref import Cluster


class EfsFileSystem(Stack):
    __efs_fs: efs.FileSystem
    __efs_sg: ec2.SecurityGroup

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.cluster = Cluster(self, "EksCluster").cluster

        if self.cluster is None:
            raise ValueError(
                "Cluster can not be none, need to initialise a cluster reference first"
            )

        self.__create_efs_security_group(vpc=self.cluster.vpc)
        self.__create_efs(vpc=self.cluster.vpc)
        self.__push_fs_id_to_ssm()

    def __create_efs_security_group(self, vpc: ec2.Vpc):
        self.__efs_sg = ec2.SecurityGroup(
            self,
            "EfsSecurityGroup",
            vpc=vpc,
            allow_all_outbound=True,
            description="Allow Inbound EFS Traffic on EKS Cluster",
        )

        self.__efs_sg.add_ingress_rule(
            peer=ec2.Peer.ipv4(self.cluster.vpc.vpc_cidr_block),
            connection=ec2.Port.tcp(2049),
            description="Allow inbound EFS traffic",
        )

    def __create_efs(self, vpc: ec2.Vpc):
        self.__efs_fs = efs.FileSystem(
            self,
            "EfsFileSystem",
            vpc=vpc,
            allow_anonymous_access=True,
            lifecycle_policy=efs.LifecyclePolicy.AFTER_14_DAYS,
            performance_mode=efs.PerformanceMode.GENERAL_PURPOSE,
            throughput_mode=efs.ThroughputMode.ELASTIC,
            out_of_infrequent_access_policy=efs.OutOfInfrequentAccessPolicy.AFTER_1_ACCESS,
            security_group=self.__efs_sg,
            removal_policy=RemovalPolicy.DESTROY,
        )

    def __push_fs_id_to_ssm(self):
        _ = ssm.StringParameter(
            self,
            "EfsFileSystemId",
            parameter_name="/omnispin/eks/efs/fs_id",
            string_value=self.__efs_fs.file_system_id,
        )
