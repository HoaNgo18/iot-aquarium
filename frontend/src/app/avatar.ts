const SIZE = 256

/** Centre-crops a picture to a small square JPEG, so that the server only ever stores a few KB. */
export async function squareJpeg(file: Blob): Promise<string> {
  const picture = await createImageBitmap(file).catch(() => { throw new Error('Không đọc được ảnh này. Hãy chọn ảnh JPG hoặc PNG.') })
  const side = Math.min(picture.width, picture.height), canvas = document.createElement('canvas')
  canvas.width = canvas.height = SIZE
  const context = canvas.getContext('2d')!
  context.fillStyle = 'white' // JPEG has no transparency.
  context.fillRect(0, 0, SIZE, SIZE)
  context.imageSmoothingQuality = 'high'
  context.drawImage(picture, (picture.width - side) / 2, (picture.height - side) / 2, side, side, 0, 0, SIZE, SIZE)
  picture.close()
  return canvas.toDataURL('image/jpeg', 0.85)
}
