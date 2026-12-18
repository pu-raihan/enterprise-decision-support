<script setup lang="ts">
import { nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { X } from '@lucide/vue'
import type { CreateRequestInput } from '../types/domain'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ close: []; submit: [value: CreateRequestInput] }>()
const error = ref('')
const dialog = ref<HTMLElement | null>(null)
let previousFocus: HTMLElement | null = null
const form = reactive({ title: '', category_id: 'investment_selection', requested_decision_type: '', created_by: 'M Raihan', objective: '', scope: '', constraintsText: '', assumption_summary: '' })

watch(() => props.open, async (open) => {
  if (open) {
    previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    await nextTick()
    dialog.value?.querySelector<HTMLElement>('input, select, textarea, button')?.focus()
  } else {
    previousFocus?.focus()
  }
}, { immediate: true })

onBeforeUnmount(() => previousFocus?.focus())

function submit() {
  const constraints = form.constraintsText.split('\n').map((item) => item.trim()).filter(Boolean)
  if (!form.title.trim() || !form.requested_decision_type.trim() || !form.objective.trim() || !form.scope.trim()) {
    error.value = 'Complete the required request and context fields.'
    return
  }
  if (constraints.length === 0) {
    error.value = 'Add at least one explicit constraint or write “None supplied”.'
    return
  }
  error.value = ''
  emit('submit', { title: form.title, category_id: form.category_id, requested_decision_type: form.requested_decision_type, created_by: form.created_by, context: { objective: form.objective, scope: form.scope, constraints, assumption_summary: form.assumption_summary || null } })
  Object.assign(form, { title: '', requested_decision_type: '', objective: '', scope: '', constraintsText: '', assumption_summary: '' })
}

function onDialogKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    event.preventDefault()
    emit('close')
    return
  }
  if (event.key !== 'Tab' || !dialog.value) return
  const items = [...dialog.value.querySelectorAll<HTMLElement>('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])')]
    .filter((item) => item.offsetParent !== null)
  if (!items.length) return
  if (event.shiftKey && document.activeElement === items[0]) {
    event.preventDefault()
    items.at(-1)?.focus()
  } else if (!event.shiftKey && document.activeElement === items.at(-1)) {
    event.preventDefault()
    items[0]?.focus()
  }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="modal-backdrop" role="presentation" @click.self="emit('close')">
      <section ref="dialog" class="clay-modal" role="dialog" aria-modal="true" aria-labelledby="create-request-title" tabindex="-1" @keydown="onDialogKeydown">
        <header class="modal-header"><div><p class="eyebrow">NEW WORKSPACE</p><h2 id="create-request-title">Create decision request</h2><p>Capture the request and initial context. No workflow is started automatically.</p></div><button class="icon-button" aria-label="Close dialog" @click="emit('close')"><X :size="18" /></button></header>
        <form class="modal-form" @submit.prevent="submit">
          <label>Request title<input v-model="form.title" class="clay-input" required maxlength="200" placeholder="e.g. Evaluate regional expansion" /></label>
          <div class="form-row"><label>Category<select v-model="form.category_id" class="clay-input"><option value="market_expansion">Market expansion</option><option value="investment_selection">Investment selection</option><option value="supplier_selection">Supplier selection</option><option value="operational_optimisation">Operational optimisation</option></select></label><label>Requested decision<input v-model="form.requested_decision_type" class="clay-input" required placeholder="What decision is needed?" /></label></div>
          <label>Objective<input v-model="form.objective" class="clay-input" required placeholder="Desired outcome" /></label>
          <label>Scope<input v-model="form.scope" class="clay-input" required placeholder="Scope boundaries" /></label>
          <label>Constraints <small>One per line</small><textarea v-model="form.constraintsText" class="clay-input textarea" required placeholder="Budget or timing limits; or None supplied" /></label>
          <label>Assumption summary <small>Optional</small><textarea v-model="form.assumption_summary" class="clay-input textarea" placeholder="Known assumptions or gaps" /></label>
          <p v-if="error" class="form-error" role="alert">{{ error }}</p>
          <div class="modal-actions"><button type="button" class="clay-button secondary" @click="emit('close')">Cancel</button><button type="submit" class="clay-button primary">Create Pre-Prod request</button></div>
          <p class="form-footnote">This action changes demo data in this browser session only.</p>
        </form>
      </section>
    </div>
  </Teleport>
</template>