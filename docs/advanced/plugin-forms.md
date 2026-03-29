# Plugin Forms

A common pattern in extensible applications is a form that **collects input fields from multiple plugins** — for example a registration or settings page where every installed plugin can contribute its own fields.  GDAPS provides `PluginForm` and `PluginFormMixin` for exactly this purpose.

## How it works

1. You define a **form extension point** — a concrete interface that inherits from `IFormFieldProvider`.
2. Your form subclasses `PluginForm` and sets `interface` to that extension point.
3. Plugins implement the concrete interface and contribute fields, validation logic, and save behaviour.

Everything else — wiring up fields, calling validation hooks, delegating to plugin save methods — is handled automatically by `PluginForm`.

## 1. Define the extension point

Put the extension-point interface in your app's `api/interfaces.py`:

```python
# myapp/api/interfaces.py
from gdaps.api.interfaces import IFormFieldProvider

class IRegistrationFormFields(IFormFieldProvider):
    """Extension point for the user registration form."""
```

## 2. Create the form

```python
# myapp/forms.py
from django import forms
from gdaps.forms import PluginForm
from myapp.api.interfaces import IRegistrationFormFields

class RegistrationForm(PluginForm):
    interface = IRegistrationFormFields

    # Your own fields come first …
    username = forms.CharField(max_length=150)
    password = forms.CharField(widget=forms.PasswordInput)

    def save(self):
        user = User.objects.create_user(
            username=self.cleaned_data["username"],
            password=self.cleaned_data["password"],
        )
        # Delegate saving to all plugins
        self.save_plugins()
        return user
```

## 3. Implement the interface in a plugin

```python
# myplugin/forms.py
from django import forms
from myapp.api.interfaces import IRegistrationFormFields

class NewsletterFields(IRegistrationFormFields):
    # Lower weight → fields appear earlier in the form (default: 0)
    weight = 10

    def get_fields(self):
        return {
            "subscribe_newsletter": forms.BooleanField(
                required=False,
                label="Subscribe to our newsletter",
            )
        }

    def clean(self, form):
        # Optional: cross-field validation.
        # Use form.add_error() to attach errors to specific fields.
        pass

    def save(self, form):
        if form.cleaned_data.get("subscribe_newsletter"):
            # … persist the preference
            pass
```

## IFormFieldProvider Reference

`IFormFieldProvider` defines three optional methods that plugin implementations can override:

`get_fields() → dict`
:   Return a `{field_name: Field}` mapping.  Fields are added to the host form in
    ascending `weight` order.  All fields from the same plugin appear consecutively,
    providing natural visual grouping.  Return an empty dict (the default) to
    contribute no fields.

`clean(form) → None`
:   Called automatically during the form's `clean()` cycle, after Django's own
    field-level validation.  Use `form.add_error(field_name, message)` to attach
    validation errors so they are rendered next to the relevant field.

`save(form) → None`
:   Called by `PluginForm.save()` (or `save_plugins()` for `ModelForm`).
    Access submitted values through `form.cleaned_data`.

`weight`
:   An integer that controls the order in which this plugin's fields appear
    relative to other plugins.  Lower values appear first (default: `0`).

`title`
:   A string that provides a human-readable label for this plugin's section
    in the rendered form.  Used by the `fields_by_plugin` property and
    template helpers to render section headers.  Defaults to `""`.

## Using with ModelForm

For `ModelForm`-based host forms, use `PluginFormMixin` instead of `PluginForm`
and call `save_plugins()` manually after the instance has been saved:

```python
from django import forms
from gdaps.forms import PluginFormMixin
from myapp.api.interfaces import IProfileFormFields

class ProfileForm(PluginFormMixin, forms.ModelForm):
    interface = IProfileFormFields

    class Meta:
        model = UserProfile
        fields = ["bio", "avatar"]

    def save(self, commit=True):
        instance = super().save(commit=commit)
        self.save_plugins()   # let plugins persist their own fields
        return instance
```

!!! note
    `PluginFormMixin` is a plain Python mixin.  It works with any `forms.Form` or
    `forms.ModelForm` subclass — just put it **before** the form base class in the
    MRO so its `__init__` and `clean()` run first.

## Field ordering and grouping

Fields contributed by plugins are appended to the form's field list in `weight`
order.  Your form's own fields always come first, followed by plugin fields in
ascending `weight` order.  All fields from a single plugin are always consecutive,
giving each plugin a natural "group" within the rendered form.

To influence where your plugin's fields appear relative to others, set a lower
(earlier) or higher (later) `weight`:

```python
class EarlyPlugin(IMyFormFields):
    weight = -10   # appears before plugins with weight 0

class LatePlugin(IMyFormFields):
    weight = 50    # appears after plugins with weight 0
```

## Rendering grouped fields in templates

When you render a form with `{{ form }}`, all fields are rendered in a flat list
with no visual separation between plugins. For better UX, you may want to render
section headers or wrap each plugin's fields in a `<fieldset>`.

Each plugin field carries two attributes you can use in templates:

- `field._plugin` — the plugin instance (or `None` for host form fields)
- `field._plugin_title` — the plugin's `title` attribute (defaults to `""`)

### Option 1: Using `{% ifchanged %}`

```django
{% for field in form %}
    {% ifchanged field._plugin %}
        {% if field._plugin %}<h3>{{ field._plugin_title }}</h3>{% endif %}
    {% endifchanged %}
    {{ field }}
{% endfor %}
```

### Option 2: Using `fields_by_plugin`

The `fields_by_plugin` property returns a list of `(plugin, fields)` tuples,
grouped by plugin with host form fields first:

```django
{% for plugin, fields in form.fields_by_plugin %}
    {% if plugin %}
        <fieldset>
            <legend>{{ plugin.title }}</legend>
    {% else %}
        <fieldset>
            <legend>Your Details</legend>
    {% endif %}
    {% for field in fields %}{{ field }}{% endfor %}
    </fieldset>
{% endfor %}
```

The first tuple has `None` as the plugin for fields defined directly on the form
class. Subsequent tuples contain the plugin instance and its contributed fields.

### Setting a section title

Each plugin can define a `title` attribute to display a human-readable section header:

```python
class ProfileAvatarFields(IProfileFormFields):
    weight = 10
    title = "Profile Picture"

    def get_fields(self):
        return {"avatar": forms.ImageField(required=False)}
```

If no `title` is set, the section header will be empty (useful when you only need
the grouping without titles).
