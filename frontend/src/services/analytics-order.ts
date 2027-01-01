// 数字字符串已经由 result-contract 校验。比较时保留大整数、小数与指数的全部有效位。
export function magnitude(raw: string) {
  const [coefficient, exponent = '0'] = raw.replace(/^-/, '').split(/[eE]/)
  const [whole, fraction = ''] = coefficient!.split('.')
  const significant = (whole + fraction).replace(/^0+/, '')
  const sign = significant ? (raw.startsWith('-') ? -1 : 1) : 0
  return {
    sign,
    power: sign ? BigInt(significant.length - fraction.length) + BigInt(exponent) : 0n,
    digits: significant.replace(/0+$/, ''),
  }
}

type Magnitude = ReturnType<typeof magnitude>
export function compareMagnitude(a: Magnitude, b: Magnitude) {
  if (a.sign !== b.sign) return a.sign - b.sign
  if (a.power !== b.power) return a.sign * (a.power < b.power ? -1 : 1)
  return a.digits === b.digits ? 0 : a.sign * (a.digits < b.digits ? -1 : 1)
}
