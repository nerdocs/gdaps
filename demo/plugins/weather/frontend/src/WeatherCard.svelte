<script>
  // Props come from the slot's data-gdaps-props, plus what the shell adds:
  // `label` from IFrontendComponent.label, and `gdaps` with the slot context.
  let { user = "someone", label = "Weather" } = $props();

  let temperature = $state(21);
</script>

<section class="card">
  <h2>{label}</h2>
  <p>Good day, {user}. It is {temperature} °C.</p>
  <button onclick={() => (temperature += 1)}>Warmer</button>
</section>

<style>
  .card {
    border: 1px solid #ccc;
    border-radius: 6px;
    padding: 1rem;
    margin-bottom: 1rem;
  }
</style>
