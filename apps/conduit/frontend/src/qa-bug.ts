// QA benchmark: the active planted bug, served by nginx from the QA_BUG env var.
let active = ''

export async function loadQaBug(): Promise<void> {
  try {
    active = (await (await fetch('/qa-config.json')).json()).bug ?? ''
  }
  catch {
    active = ''
  }
}

export const isBug = (id: string): boolean => active === id
