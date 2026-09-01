<script>
  // `count` comes from the shared @demo/ui library, not from this bundle: the
  // import is bare, and the import map resolves it. The notes card imports the
  // very same store, so the number below is the same object in both.
  import { count } from "@demo/ui";

  // Props come from the slot's data-gdaps-props, plus what the shell adds:
  // `label` from IFrontendComponent.label, and `gdaps` with the slot context.
  let { user = "someone", label = "Weather" } = $props();

  let temperature = $state(21);
</script>

<section class="card">
  <h2>{label}</h2>
  <p>Good day, {user}. It is {temperature} °C.</p>
  <button onclick={() => (temperature += 1)}>Warmer</button>
  <button onclick={() => count.update((n) => n + 1)}>
    Report it ({$count})
  </button>
</section>

<style>
  .card {
    border: 1px solid #ccc;
    border-radius: 6px;
    padding: 1rem;
    margin-bottom: 1rem;
  }
</style>
