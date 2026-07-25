# Interfaces

Plugins can define interfaces, which can then be implemented by other plugins. The cookiecutter template contains an `<app_name>/api/interfaces.py` file automatically. It's not obligatory to put all Interface definitions in `api.interfaces`, but it is a recommended coding style for GDAPS plugins:

```python
from gdaps import Interface

class ITextRenderer(Interface):
    """Documentation of the interface"""

    __instantiate_plugins__ = True  # is the default
    text_type = None

    def render(self):
        pass
```

## Predefined Attributes

### `__instantiate_plugins__`

If ``__instantiate_plugins__ = True`` is set (which is the default), implementations are **instantiated when registered**. Iterating over the interface directly returns **instances** of the plugin.


```python
for plugin in ITextRenderer:
    compiled_text = plugin.render()
```

If you use `__instantiate_plugins__ = False`, the plugins are not instantiated at registration, and iterations over 
instances will return **classes**, not instances. This may be desired for reducing memory footprint, for data classes, 
or plugin classes that just contain static or class methods.

```python

class INonInstanceInterface(Interface):
    __instantiate_plugins__ = False
    name:str ="Default name"
    
    @classmethod
    def some_classmethod(cls):
        pass

class MyPlugin(INonInstanceInterface):
    
    @classmethod
    def some_classmethod(cls):
        print(cls)

for plugin in INonInstanceInterface:
    print(plugin.name)  # class attribute: INonInstanceInterface.name
    plugin.some_classmethod()
    # if you need instances, you have to instantiate the plugin here.
    # this is not recommended.
    p = plugin()
    p.do_something()
```

### Using Mixins for Similar Interfaces

Interfaces can not be inherited to create other interfaces. If you subclass an interface, you will create an 
[Implementation](implementations.md) instead.

If you want to create some similar interfaces, use Mixins:

```python
class IQuackWalkMixin:
    def do_something(self):
        pass

    def walk(self):
        pass

 class IDuck(IQuackWalkMixin):
    name = "Duck"

class IGoose(IQuackWalkMixin):
    name = "Goose"
```

This way you can create interfaces that inherit from one or more mixins.

## Abstract Interfaces

Sometimes you want to create a base class for multiple interfaces that shares common logic or attributes, but shouldn't be registered as a standalone interface itself. You can achieve this by setting the `__abstract__ = True` attribute in the class definition.

```python
from gdaps.api import Interface

class IBaseInterface(Interface):
    __abstract__ = True
    
    def common_method(self):
        # some shared logic
        pass

class IReal(IBaseInterface):
    # This will be registered as a real interface
    pass

class AnotherReal(IBaseInterface):
    # This will also be registered
    pass
```

Abstract interfaces:
* Are **not registered** in the interface registry.
* Cannot be iterated over (since they aren't registered).
* Serve purely as base classes for other interfaces.

Note that `__abstract__` is **not inherited**. Subclasses of an abstract interface are considered real interfaces unless they also explicitly set `__abstract__ = True`.

## Truthiness

Interfaces and implementations are **always truthy** — `if impl:` tells you that you have an object, not how
many plugins are involved:

```python
impl = IMyInterface.first()
if impl:  # True whenever `first()` returned something
    impl.do_something()
```

To ask whether an interface has any enabled plugins, count them explicitly:

```python
if len(IMyInterface) > 0:
    ...
```

## Interface Naming Convention

Interface names should start with "I" (e.g., `IMyInterface`). This is a convention, not a requirement, but it helps identify interfaces in the codebase.

## Predefined Interfaces

GDAPS provides several predefined interfaces in `gdaps.api.interfaces` that you can use or extend:

### IFormFieldProvider

An interface for contributing fields to plugin-aware forms. See [Plugin Forms](../advanced/plugin-forms.md) for details.

```python
from gdaps.api.interfaces import IFormFieldProvider

class IRegistrationFormFields(IFormFieldProvider):
    pass
```

Methods to implement:
- `get_fields() -> dict`: Return `{field_name: Field}` dict
- `clean(form) -> None`: Cross-field validation
- `save(form) -> None`: Persist data after form valid

Attributes:
- `weight: int`: Controls field ordering (lower = earlier)
- `title: str`: Section header for the plugin's fields

### ITemplatePlugin

For rendering plugin content in templates.

```python
from gdaps.api.interfaces import ITemplatePlugin

class IMenuItem(ITemplatePlugin):
    pass

class MyMenuItem(IMenuItem):
    template = "<li>My Link</li>"
    weight = 0
```

### IViewExtension

For extending Django views with plugin hooks.

```python
from gdaps.api.interfaces import IViewExtension

class IMyViewExtension(IViewExtension):
    def alter_context_data(self, **kwargs) -> dict:
        return {"extra": "data"}
    
    def alter_response(self, request, response, *args, **kwargs) -> None:
        response["X-Custom"] = "value"
    
    def form_valid(self, form, response) -> None:
        pass
```
