import logging

from pathlib import Path
from django.conf import settings
from django.core.management.base import CommandError, BaseCommand


logger = logging.getLogger(__name__)

try:
    # if git is available, make use of git username/email config data
    import git

    reader = git.Repo.init(settings.BASE_DIR).config_reader()
except ImportError:
    reader = None
    logger.info(
        "Could not import git. Please install the 'gitpython' package, and set author/email data in your ~/.gitconfig if you want to determine author/email automatically."
    )
except git.exc.GitCommandNotFound:
    reader = None
    logger.info("git is not installed. Please install it to use git bindings in python")


def get_user_data(key, default=""):
    if reader:
        return reader.get_value("user", key, default)
    else:
        return ""


class Command(BaseCommand):
    """Management command to create a GDAPS plugin from a cookiecutter template."""

    plugin_path = Path.cwd()
    help = (
        "Creates a GDAPS plugin from a cookiecutter template in the current "
        "working directory.\n\n"
        "If a .plugin_template/ directory exists in the project root, its "
        "contents are rendered with the same context and overlaid on top of "
        "the generated plugin (project-specific overrides)."
    )
    missing_args_message = "You must provide a plugin name."

    def add_arguments(self, parser):
        parser.add_argument("name")

    def handle(self, name: str, **options):
        try:
            from cookiecutter.main import cookiecutter
        except ImportError:
            raise CommandError(
                "You have to install cookiecutter to make this command work."
            )

        if not name.isidentifier():
            raise CommandError(
                "The <name> parameter has to be a valid Python identifier."
            )

        logger.debug(f"Using plugin directory: {self.plugin_path}")

        extra_context = {
            "project_slug": settings.PROJECT_NAME,
            "project_title": settings.PROJECT_TITLE,
            "plugin_title": name.replace("_", " ").capitalize(),
            "app_name": name,
            "author": get_user_data("name"),
            "author_email": get_user_data("email"),
        }

        try:
            target_path = Path(
                cookiecutter(
                    "gl:nerdocs/gdaps-plugin-cookiecutter",
                    extra_context=extra_context,
                    output_dir=self.plugin_path,
                    no_input=True,
                )
            )

            # Apply project-specific overlay template if present.
            # GDAPS assumes a src-based layout where BASE_DIR points to src/
            # and the project root is BASE_DIR.parent.
            overlay_dir = settings.BASE_DIR.parent / ".plugin_template"
            if overlay_dir.is_dir():
                logger.info(f"Applying project overlay from {overlay_dir}")
                cookiecutter(
                    str(overlay_dir),
                    extra_context=extra_context,
                    output_dir=self.plugin_path,
                    no_input=True,
                    overwrite_if_exists=True,
                )

            package_name = f"{settings.PROJECT_NAME}-{name}"
            logger.info(
                f"\nSuccessfully created plugin: {target_path}\n"
                f"* Please edit '{target_path / 'pyproject.toml'}' to your needs.\n"
                f"* Install the plugin locally using 'uv add -e {self.plugin_path / package_name}'\n"
                f"  Or you can add the plugin directly to your INSTALLED_APPS if you want it bundled with your application.\n"
                f"* Don't forget to call 'manage.py syncplugins' after installing a new plugin to keep "
                f"your DB in sync.\n"
            )
        except Exception as e:
            logger.critical(f"There was an error with cookiecutter: \n {e}")
