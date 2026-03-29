# Implementations

After defining an interface, any plugin found by GDAPS can implement this interface. You can then easily implement an interface in any other file (in the same plugin or in another plugin) by subclassing the interface.

Let's imagine a simple interface for letting plugins modify persons after creating them in a view:

```python
class IModifyPersonAfterCreate(Interface)
    """Modify persons after creating them in a view"""
    def modify(self, person: Person):
        """modify the person"""
```

## Using Implementations

You can straight-forwardly use implementations that are bound to an interface by iterating over that interface, anywhere in your code - here in the CreateView of the main app:

```python
from django.views.generic import CreateView
from myproject.plugins.fooplugin.api.interfaces import IModifyPersonAfterCreate

class CreatePersonView(CreateView):
    ...

    def form_valid(self, form):
        for plugin in IModifyPersonAfterCreate:
            plugin.modify(form.instance)
```

## Creating an Implementation

After defining an interface, any plugin found by GDAPS can implement this interface, let's say we want to capitalize the first name of the person:

```python
from myproject.plugins.fooplugin.api.interfaces import IModifyPersonAfterCreate

class PersonFirstnameCapitalizer(IModifyPersonAfterCreate):
    weight = 10

    def modify(self, person):
        person.first_name = person.first_name.capitalize()
```

## Weight Attribute

Implementations can define a `weight` attribute to control the order in which they are called:

```python
class EarlyImplementation(IMyInterface):
    weight = -10  # runs first

class DefaultImplementation(IMyInterface):
    weight = 0  # default

class LateImplementation(IMyInterface):
    weight = 10  # runs last
```

Lower weight values run first.

## Instance vs Class Access

Depending on the `__instantiate_plugins__` Meta flag, iterating over an Interface returns either a **class** (`__instantiate_plugins__ = False`) or an **instance**(`__instantiate_plugins__ = True`), which is the default.

## Interface Methods

Interfaces can define methods that implementations must implement:

```python
class IProcessor(Interface):
    def process(self, data):
        """Process the given data and return the result."""
        pass
```

Implementations must provide a concrete implementation of all methods defined in the interface.

## Checking if a Class Implements an Interface

You can check if a class implements an interface using the `in` operator:

```python
from myproject.core.api.interfaces import IMyInterface

class MyImplementation(IMyInterface):
    pass

if MyImplementation in IMyInterface:
    print("MyImplementation implements IMyInterface")
```
