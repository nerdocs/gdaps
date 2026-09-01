<script>
  // The same two imports the weather card makes, resolved through the same
  // import map entry. One store, one Badge implementation, one stylesheet —
  // across two bundles that were built independently and know nothing of each
  // other.
  import { Badge, count } from "@demo/ui";

  /**
   * Demonstrates the unmount veto.
   *
   * If this plugin is disabled while the note holds unsaved text, tearing the
   * component down would throw that text away. So it cancels the
   * `gdaps:slot-will-unmount` event and keeps running, marked stale, until the
   * user saves or discards — then it releases itself.
   */
  let { user = "someone", label = "Notes", gdaps } = $props();

  let text = $state("");
  let saved = $state("");
  let stale = $state(false);

  let dirty = $derived(text !== saved);

  $effect(() => {
    const host = gdaps.host;

    function onWillUnmount(event) {
      if (!dirty) return;
      // Keep the unsaved note. The shell marks us stale and asks again later.
      event.preventDefault();
      stale = true;
    }

    host.addEventListener("gdaps:slot-will-unmount", onWillUnmount);
    return () => host.removeEventListener("gdaps:slot-will-unmount", onWillUnmount);
  });

  function save() {
    saved = text;
    if (stale) release();
  }

  function discard() {
    text = saved;
    if (stale) release();
  }

  function release() {
    // Withdraw the veto: the shell may tear us down now.
    window.gdaps.release(gdaps.slot, gdaps.plugin, gdaps.component);
  }
</script>

<section class="card" class:stale>
  <h2>{label} <Badge label="reports" value={$count} /></h2>

  {#if stale}
    <p class="warning">
      This plugin was switched off. Your note is still here — save or discard it
      and the card will close.
    </p>
  {/if}

  <label>
    Note for {user}
    <textarea bind:value={text} rows="3"></textarea>
  </label>

  <button onclick={save} disabled={!dirty}>Save</button>
  <button onclick={discard} disabled={!dirty}>Discard</button>
</section>

<style>
  .card {
    border: 1px solid #ccc;
    border-radius: 6px;
    padding: 1rem;
    margin-bottom: 1rem;
  }
  .card.stale {
    border-color: #c96;
    background: #fff8ee;
  }
  .warning {
    color: #a60;
  }
  textarea {
    display: block;
    width: 100%;
  }
</style>
