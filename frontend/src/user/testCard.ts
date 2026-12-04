import type { PaymentMethodBody } from '../api'

/**
 * 生成一张“测试银行卡”。
 *
 * 卡号取自支付网关公开的测试卡号（Stripe 文档），符合各卡组织的号段、位数与 Luhn 校验，
 * 但不属于任何真实持卡人——不使用随机生成的号码，避免碰巧撞上真实卡。
 * CVV 位数按卡组织：American Express 4 位，其余 3 位；有效期为未来 1–5 年。
 */
const TEST_CARDS = [
  { brand: 'Visa', number: '4242424242424242' },
  { brand: 'Visa 借记卡', number: '4000056655665556' },
  { brand: 'Mastercard', number: '5555555555554444' },
  { brand: 'Mastercard 2 系列', number: '2223003122003222' },
  { brand: 'Mastercard 借记卡', number: '5200828282828210' },
  { brand: 'American Express', number: '378282246310005' },
  { brand: 'Discover', number: '6011111111111117' },
  { brand: 'JCB', number: '3566002020360505' },
] as const

const FIRST_NAMES = ['ALEX', 'JORDAN', 'TAYLOR', 'MORGAN', 'CASEY', 'RILEY', 'JAMIE', 'AVERY']
const LAST_NAMES = ['SMITH', 'JOHNSON', 'BROWN', 'MILLER', 'DAVIS', 'WILSON', 'TAYLOR', 'CLARK']
const ADDRESSES = [
  { address_line1: '1600 Amphitheatre Pkwy', city: 'Mountain View', postal_code: '94043' },
  { address_line1: '1 Infinite Loop', city: 'Cupertino', postal_code: '95014' },
  { address_line1: '350 5th Ave', city: 'New York', postal_code: '10118' },
  { address_line1: '233 S Wacker Dr', city: 'Chicago', postal_code: '60606' },
]

const pick = <T,>(list: readonly T[]): T => list[Math.floor(Math.random() * list.length)]
const digits = (n: number) => Array.from({ length: n }, () => Math.floor(Math.random() * 10)).join('')

export function luhnValid(number: string): boolean {
  let sum = 0
  for (let i = 0; i < number.length; i++) {
    let d = Number(number[number.length - 1 - i])
    if (i % 2) d = d > 4 ? d * 2 - 9 : d * 2
    sum += d
  }
  return sum % 10 === 0
}

export function makeTestCard(): PaymentMethodBody & { number: string; cvv: string } {
  const card = pick(TEST_CARDS)
  const now = new Date()
  const year = now.getFullYear() + 1 + Math.floor(Math.random() * 5)
  return {
    label: `测试卡 · ${card.brand}`,
    holder: `${pick(FIRST_NAMES)} ${pick(LAST_NAMES)}`,
    number: card.number,
    exp_month: 1 + Math.floor(Math.random() * 12),
    exp_year: year,
    cvv: digits(card.brand === 'American Express' ? 4 : 3),
    country: 'US',
    ...pick(ADDRESSES),
  }
}
