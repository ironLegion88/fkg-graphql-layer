export interface SelectableCyNode {
  length: number
  selected(): boolean
  select(): void
}

export interface SelectableCyInstance {
  batch(fn: () => void): void
  $(selector: string): { unselect(): void }
  getElementById(id: string): SelectableCyNode
}

export function syncCytoscapeSelection(
  cy: SelectableCyInstance,
  selectedId: string | null,
): void {
  cy.batch(() => {
    cy.$(':selected').unselect()
    if (!selectedId) return
    const node = cy.getElementById(selectedId)
    if (node && node.length > 0 && !node.selected()) {
      node.select()
    }
  })
}
