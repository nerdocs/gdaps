import os
import re
from django.core.exceptions import ValidationError

plugin_components_directory_name = "components"
plugin_models_directory_name = "models"
plugin_required_directories = [
    plugin_components_directory_name,
    plugin_models_directory_name,
]  # Todo: Check if they are provided


def validate_plugin_directory(file_path):
    file_path += "/" if file_path[-1] != "/" else ""

    # check if all required directories exist
    for dir in plugin_required_directories:
        if dir != plugin_models_directory_name:  # models are not required
            path = "{}{}".format(file_path, dir)
            if not os.path.isdir(path):
                raise ValidationError(
                    "The required directory '{}' does not exist.".format(dir)
                )

    # check if components directory conains a .js or .jsx file
    component_files = os.listdir(
        "{}{}".format(file_path, plugin_components_directory_name)
    )
    if len([c for c in component_files if c.lower().endswith(".js") or c.lower().endswith(".jsx")]) == 0:
        raise ValidationError(
            "The component directory must contain at least one .js or .jsx file."
        )
    # Todo: Check if a .js or .jsx file with the name of the plugin exists and contains a default export React.Component


def validate_plugin_archive_fileextension(value):
    ext = os.path.splitext(value.name)[1]  # [0] returns path+filename
    valid_extensions = [".zip"]
    if ext.lower() not in valid_extensions:
        raise ValidationError("Unsupported file extension.")
