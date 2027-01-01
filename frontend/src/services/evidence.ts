export interface CanvasMark {
  page: number
  bbox: [number, number, number, number]
  text?: string
  label?: string
}

export function pageMarks<T extends CanvasMark>(items: T[] | undefined, page: number): T[] {
  if (!Number.isSafeInteger(page) || page < 1 || !Array.isArray(items)) return []
  return items.filter(item => {
    if (item?.page !== page || !Array.isArray(item.bbox) || item.bbox.length !== 4 || !item.bbox.every(Number.isFinite)) return false
    const [x1, y1, x2, y2] = item.bbox
    return x1 >= 0 && x1 < x2 && x2 <= 1 && y1 >= 0 && y1 < y2 && y2 <= 1
      && !(x1 === 0 && y1 === 0 && x2 === 1 && y2 === 1)
  })
}
