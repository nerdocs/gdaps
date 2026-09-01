<script>
  // A design-system component. Its styling comes from the library's own
  // stylesheet, which {% frontend_head %} links once — not from a <style> block
  // that every consuming bundle would carry a copy of.
  let { label = "", value = "" } = $props();
</script>

<span class="demo-badge">
  {#if label}<span class="demo-badge__label">{label}</span>{/if}
  <span class="demo-badge__value">{value}</span>
</span>
