/** Lets a page with unsaved changes stop a move to another page until the person agrees. */
let unsaved: (() => boolean) | null = null
export const setUnsaved = (check: (() => boolean) | null) => { unsaved = check }
export const hasUnsaved = () => unsaved?.() ?? false
