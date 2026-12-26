import type { GraphRelationship } from '../interfaces/models'

export type EdgeDirection = 'In' | 'Out'

export function relationshipDirectionFor(
  rel: Pick<GraphRelationship, 'source' | 'target'>,
  focalEntityId?: string | null,
): EdgeDirection {
  if (focalEntityId && rel.target.id === focalEntityId && rel.source.id !== focalEntityId) {
    return 'In'
  }
  return 'Out'
}
