import boto3

ssm = boto3.client("ssm")


def get_parameter(parameter_name: str) -> str | None:
    try:
        response = ssm.get_parameter(Name=parameter_name, WithDecryption=True)
        return response["Parameter"]["Value"]

    except ssm.exceptions.ParameterNotFound:
        print(f"Parameter {parameter_name} not found")
        return None

    except Exception as e:
        print(e)
        return None
