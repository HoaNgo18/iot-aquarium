export function clarityLabel(value: number | null | undefined, state: string | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return 'Chưa có số đo'
  if (value > 120) return 'Ngoài dải đo'
  return ({ clear: 'Trong', slight: 'Hơi đục', cloudy: 'Đục' } as Record<string, string>)[state ?? ''] ?? 'Chờ đánh giá'
}
