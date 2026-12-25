export type Row = {
  key: string; title: string; what: string; why: string; age: string; url: string
  who?: string; meta?: string; prompt?: string; detail?: string; tags?: string[]; blocked?: string; lines?: number
  warn?: boolean; done?: boolean; drafted?: boolean; approvable?: boolean
  choices?: { label: string; prompt: string }[]
}
// The order of the reviews: oldest request first, or fewest changed lines first.
export type ReviewSort = 'oldest' | 'smallest'
export type Fold = { id: 'low' | 'paused'; label: string; rows: Row[] }
// What `software-factory sidebar` prints. `links`: the address of every item and pull request that a row
// names, under its name as the row writes it.
export type Board = {
  paused: string
  sets: Row[]; ready: Row[]; focus: Row[]; yours: Row[]; stalled: Row[]; next: Row[]; agents: Row[]; waiting: Row[]; folds: Fold[]
  links: Record<string, string>; tagsNote?: string
  reviews?: Row[]; reviewsNote?: string
  coming: Row[]; pulse: { text: string; warn?: boolean }[]
}

declare module 'claude-code' {
  interface PluginState {
    'software-factory': {
      board: Shaped<Board | { error: string } | null>; isSidebarOpen: boolean; toggled: string[]
      reviewSort: ReviewSort; reviewsRefreshing: boolean
    }
  }
}
