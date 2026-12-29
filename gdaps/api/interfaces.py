from django.template.context import Context

from gdaps.api.base import Interface


class IFormFieldProvider(Interface):
    """Abstract base interface for contributing fields to a :class:`~gdaps.forms.PluginForm`.

    Define a **concrete** interface that inherits from this class to create a form
    extension point, then assign that concrete interface to the ``interface`` attribute
    of a :class:`~gdaps.forms.PluginForm` subclass.  Plugins implement the concrete
    interface to participate in the form.

    Example::

        # your_app/api/interfaces.py
        from gdaps.api.interfaces import IFormFieldProvider

        class IRegistrationFormFields(IFormFieldProvider):
            pass

        # your_app/forms.py
        from gdaps.forms import PluginForm
        from your_app.api.interfaces import IRegistrationFormFields

        class RegistrationForm(PluginForm):
            interface = IRegistrationFormFields
            username = forms.CharField()

            def save(self):
                # handle own fields …
                self.save_plugins()   # delegate to plugins

        # a_plugin/forms.py
        from your_app.api.interfaces import IRegistrationFormFields

        class NewsletterFields(IRegistrationFormFields):
            weight = 10   # controls position relative to other plugins

            def get_fields(self):
                return {"subscribe": forms.BooleanField(required=False, label="Subscribe to newsletter")}

            def clean(self, form):
                # optionally add cross-field validation errors
                pass

            def save(self, form):
                subscribe = form.cleaned_data.get("subscribe", False)
                # … persist the value

    **Ordering / positioning**

    Plugin implementations are iterated in ascending ``weight`` order (lower = earlier).
    All fields returned by a single plugin appear consecutively in the form, so plugins
    are naturally "grouped" in the rendered form.  To control the position of your
    plugin's fields relative to others, set a lower or higher ``weight``.
    """

    __abstract__ = True

    #: Controls the position of this plugin's fields relative to other plugins.
    #: Lower values appear first (default: 0).
    weight: int = 0

    #: Section caption for this plugin's fields in the form
    title: str = ""

    def get_fields(self) -> dict:
        """Return form fields contributed by this plugin.

        Returns:
            A ``{field_name: Field}`` dict.  The fields are added to the host
            form in ``weight`` order; all fields from one plugin appear
            consecutively.  Return an empty dict to contribute no fields.
        """
        return {}

    def clean(self, form) -> None:
        """Validate plugin fields within the host form's ``clean()`` cycle.

        Called automatically by :meth:`~gdaps.forms.PluginFormMixin.clean` after
        Django's own field-level validation.  Use ``form.add_error(field, msg)``
        to attach validation errors to specific fields so they are displayed
        alongside those fields in the template.

        Args:
            form: the :class:`~gdaps.forms.PluginForm` instance whose
                ``cleaned_data`` is already populated.
        """

    def save(self, form) -> None:
        """Persist plugin field data from the validated form.

        Called automatically by :meth:`~gdaps.forms.PluginFormMixin.save_plugins`.
        Access submitted values through ``form.cleaned_data``.

        Args:
            form: the validated :class:`~gdaps.forms.PluginForm` instance.
        """


class ITemplatePlugin(Interface):
    """A mixin that can be inherited from to build renderable plugins.

    Create an **interface** that inherits from ITemplatePlugin. Each
    implementation must have a `template_name` (which points to the template to render).

    You can add fixed `context`, or override `get_plugin_context` which receives
    the context of the view the plugin is rendered in.

    In your template, use
    ```
    {% load gdaps %}
    <ul class="alerts">
    {% render_plugin IMyListItem %}
    </ul>
    ```
    in your template anywhere, and all of your implementations are rendered,
    one after each other, in a line. Each plugin can come from another app.
    You can change the order of the rendering using the `weight` attribute.
    """

    __abstract__ = True

    template_name: str = ""
    context: dict = {}
    weight = 0

    def get_plugin_context(self, context: Context) -> Context:
        """Override this method to add custom context to the plugin.

        :param context: the context where the plugin is rendered in.
            You can update it with own values, and return it.
            The return variable of this function will be the context
            of the rendered plugin. So if you don't update the passed
            context, but just return a new one, the plugin will not get
            access to the global context.

        Per default, it merges the plugin's ``context`` attribute into
        the given global context.
        """
        context.update(self.context)
        return context


class ISlot(Interface):
    """Declares a named extension point in the JavaScript frontend.

    A slot is the frontend counterpart of an interface: the host application
    declares *where* plugins may contribute UI, and plugins implement
    :class:`IFrontendComponent` to fill it. Slots are declared by whoever owns
    the surrounding page — usually the core application, sometimes a plugin
    that itself wants to be extended.

    Example::

        # myproject/core/frontend/__init__.py
        from gdaps.api.interfaces import ISlot

        class PatientSidebarSlot(ISlot):
            name = "patient.sidebar"
            description = "Cards shown in the right sidebar of a patient's chart."
            props_schema = {
                "type": "object",
                "properties": {"patientId": {"type": "string"}},
                "required": ["patientId"],
            }

    .. note::
        ``props_schema`` is documentation and a development-time aid — it
        describes the props the shell passes into every component mounted
        here. GDAPS does **not** validate props against it at runtime; doing
        so on every mount would cost more than it catches.
    """

    __instantiate_plugins__ = False

    #: Unique, namespaced identifier of this slot, e.g. ``"patient.sidebar"``.
    #: This is the string plugins put into ``IFrontendComponent.slot``.
    name: str = ""

    #: Human-readable explanation of what belongs in this slot.
    description: str = ""

    #: The prop contract of this slot: a plain dict or a JSON-Schema fragment.
    #: Used for documentation and dev-time checks, not enforced at runtime.
    props_schema: dict = {}

    #: The :class:`ISlotFamily` this slot is a member of, by name — or ``""``
    #: for a slot that stands alone. Members are listed under
    #: ``registry.families[<family>]``, which is how a host enumerates them
    #: without scanning slot names for a prefix.
    family: str = ""


class ISlotFamily(Interface):
    """A group of slots a host enumerates as one list — tabs, sections, rows.

    A single :class:`ISlot` is a hole the host knows by name. A *family* is
    for the case where the host does **not** know the names in advance: a
    patient's file has a tab bar, and which tabs exist depends on which
    plugins are installed. Each tab is its own slot, so a second plugin can
    add a panel *to* the medication tab; the family is what lets the file
    draw the bar without learning the medication plugin's name.

    The host declares the family, plugins declare member slots naming it::

        # patients/frontend/__init__.py  (the host of the tab bar)
        class PatientFileTabs(ISlotFamily):
            name = "patients.file.tab"
            description = "Tabs of the patient file. One slot per tab."
            props_schema = {"type": "object", "properties": {"publicId": {"type": "string"}}}

        # medication/frontend/__init__.py  (a member)
        class MedicationTabSlot(ISlot):
            name = "patients.file.tab.medication"
            family = "patients.file.tab"

    The registry lists every member slot that currently has a visible
    component, under ``families[<name>]``, in weight order — the weight and
    label of a member are those of its first component, so the plugin that
    owns a tab captions it and a second plugin adding to the same tab
    contributes content, not a second caption. A member whose name is
    ``<family>.<slug>`` carries that ``slug``; one named otherwise carries its
    full name as the slug.

    ``props_schema`` documents what the host passes into every member's
    components; it is not enforced at runtime, like :attr:`ISlot.props_schema`.

    Membership is checked by ``manage.py check``: a slot naming a family
    nobody declares is ``gdaps.E102``; a slot named ``<family>.…`` that does
    not declare the family is ``gdaps.W103`` — the prefix convention without
    the declaration is exactly the silent drift the family exists to catch.
    """

    __instantiate_plugins__ = False

    #: Unique, namespaced identifier, e.g. ``"patients.file.tab"``. Members
    #: are conventionally named ``"<name>.<slug>"``.
    name: str = ""

    #: Human-readable explanation of what a member slot is.
    description: str = ""

    #: The prop contract shared by every member slot. Documentation only.
    props_schema: dict = {}


class IFrontendComponent(Interface):
    """A Svelte component a plugin contributes to a named :class:`ISlot`.

    Implementations are declarative: they carry no behaviour beyond
    :meth:`is_available`, so they are never instantiated
    (``__instantiate_plugins__ = False``). Declare them in your plugin's
    ``frontend/__init__.py``, next to the JavaScript sources they describe.

    Example::

        # fooplugin/frontend/__init__.py
        from gdaps.api.interfaces import IFrontendComponent

        class FooSidebarCard(IFrontendComponent):
            slot = "patient.sidebar"
            component = "FooSidebar"
            weight = 10
            label = "Foo"
            frontend_api_version = "1.0"

            @classmethod
            def is_available(cls, request) -> bool:
                return request.user.has_perm("fooplugin.view_foo")

    .. warning::
        GDAPS interfaces are declared before Django's app registry is ready, so
        this module must not import models. Do every permission or model lookup
        **inside** :meth:`is_available`, which is only ever called during a
        request.
    """

    __instantiate_plugins__ = False

    #: The :attr:`ISlot.name` this component is mounted into.
    slot: str = ""

    #: Name of the export inside the plugin's bundle, e.g. ``"FooSidebar"``.
    #: Must be a named export — the shell imports the bundle as a module and
    #: picks this key out of it.
    component: str = ""

    #: Ordering within the slot; lower values are mounted first. Components
    #: with equal weight are ordered by plugin name, so the result is stable.
    weight: int = 0

    #: Optional caption, for slots that render tabs, menu entries or headings.
    #: May be a ``gettext_lazy`` string — it is resolved per request, in the
    #: requesting user's language.
    label: str | None = None

    #: The frontend API version this component was written against, e.g.
    #: ``"1.0"``. Empty means "inherit from the plugin's
    #: ``PluginMeta.frontend_api_version``"; if that is empty too, the
    #: component is excluded from the registry and a warning is logged.
    frontend_api_version: str = ""

    @classmethod
    def is_available(cls, request) -> bool:
        """Return whether this component should be offered to ``request``.

        Called once per registry request. Override to hide the component from
        users who must not see it — permissions, feature flags, tenant scope.
        Keep it fast: it runs for every component on every registry poll.

        Returning False removes the component from the registry, but it does
        **not** protect the data behind it. Authorize in the views the
        component talks to as well.
        """
        return True


class IFrontendRoute(Interface):
    """A client-side route a plugin contributes to an SPA host.

    A route says: *when the client URL matches ``path``, render the slot
    ``slot``*. It deliberately does not name a component — the slot is filled
    by the usual :class:`IFrontendComponent` implementations, so a routed
    screen is extensible by other plugins exactly like any other slot, and the
    shell needs no separate mounting path for routes.

    Implementations are declarative and are never instantiated
    (``__instantiate_plugins__ = False``). Declare them in your plugin's
    ``frontend/__init__.py``, next to the slot they render.

    Example::

        # patients/frontend/__init__.py
        from gdaps.api.interfaces import IFrontendComponent, IFrontendRoute, ISlot


        class PatientDetailSlot(ISlot):
            name = "patients.detail.screen"
            description = "The patient detail screen. Plugins may add panels."
            props_schema = {"type": "object",
                            "properties": {"patientId": {"type": "string"}}}


        class PatientDetailScreen(IFrontendComponent):
            slot = "patients.detail.screen"
            component = "PatientScreen"


        class PatientDetailRoute(IFrontendRoute):
            name = "patients.detail"
            path = "/patients/:patientId"
            slot = "patients.detail.screen"
            label = "Patient"
            frontend_api_version = "1.1"

            @classmethod
            def is_available(cls, request) -> bool:
                return request.user.has_perm("patients.view_patient")

    .. warning::
        Like every GDAPS interface, this module is imported before Django's app
        registry is ready — do not import models here. Every permission or
        model lookup belongs inside :meth:`is_available`.
    """

    __instantiate_plugins__ = False

    #: Unique, namespaced identifier, e.g. ``"patients.detail"``. The host uses
    #: it to navigate without hard-coding a path.
    name: str = ""

    #: Client path pattern, always starting with ``/``. Segments are literals,
    #: ``:param`` (exactly one segment) or ``*rest`` (catch-all, last segment
    #: only), e.g. ``"/patients/:patientId"``.
    path: str = ""

    #: The :attr:`ISlot.name` the host renders while this route is active. The
    #: matched path parameters are passed into it as props.
    slot: str = ""

    #: Human-readable title of the screen. Also the caption when the host puts
    #: the route into a navigation menu. May be a ``gettext_lazy`` string — it
    #: is resolved per request, in the requesting user's language.
    label: str | None = None

    #: Icon identifier for navigation. GDAPS passes the string through
    #: untouched — what it means is the host's design system's business.
    icon: str | None = None

    #: Whether the host should offer this route in its navigation. Detail
    #: screens are reachable but do not belong in a menu, so this is opt-in.
    nav: bool = False

    #: Navigation area the route is filed under, e.g. ``"records"``; empty
    #: files it under none. An opaque key: the host owns the list of areas,
    #: their labels, icons and order — GDAPS passes the string through
    #: untouched. Meant for routes with :attr:`nav`; a route with
    #: ``nav = False`` may name the area it belongs to as well, so the host can
    #: keep that area marked while the screen is open.
    area: str = ""

    #: Whether the host renders this route without a session. A public route
    #: is offered to anonymous requests as well, so :meth:`is_available` must
    #: return True for them; authorization stays in the endpoints the screen
    #: talks to. Hosts typically render such a screen in a bare shell.
    public: bool = False

    #: Ordering in navigation, and the tie-breaker between two routes of equal
    #: path specificity. Lower comes first.
    weight: int = 0

    #: The frontend API version this route was written against. Empty inherits
    #: from ``PluginMeta.frontend_api_version``; if that is empty too, the route
    #: is excluded and a warning is logged once.
    frontend_api_version: str = ""

    @classmethod
    def is_available(cls, request) -> bool:
        """Return whether this route should be offered to ``request``.

        Called once per registry request. Returning False removes the route
        from the registry — it hides the entry point, it does not protect
        anything. Authorize in the endpoints the screen talks to as well.
        """
        return True


class IViewExtension(Interface):
    """Abstract base interface for hooks that extend Django views.

    Subclass this to declare a concrete view-extension hook in your
    project (e.g. ``ILoginViewExtension``); plugins then implement that
    concrete subclass. ``IViewExtension`` itself is abstract and is not
    registered as an interface — direct subclasses become *new
    interfaces* (and must therefore start with a capital ``I``).
    """

    __abstract__ = True

    def alter_context_data(self, **kwargs) -> dict:
        """hook to alter context data of a view.

        Call this hook from get_context_data().
        """
        return {}

    def alter_response(self, request, response, *args, **kwargs) -> None:
        """hook to alter a response during a post/get/delete etc. request.

        Call this hook from get/post/delete().

        Attributes:
            request: the current request
            response: the response, as the post method created it so far.
                Feel free to modify it.
        """

    def form_valid(self, form, response) -> None:
        """hook that should be called by form_valid() to add plugin functionality."""
