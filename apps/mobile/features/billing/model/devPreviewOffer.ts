import type { PlanOffer } from "@/features/billing/model/purchases";

/**
 * Example prices for a development build, which has no store: so the plans page can be seen
 * as a release shows it (the period switch's saving, the price line, the trial, the payment
 * dates). A release reads the store's own and never these.
 *
 * They are the products' prices in RevenueCat (monthly_trial $9.99, yearly_trial $79.99, a
 * 3-day trial), so Expo Go shows what a build with the store shows: the Simulator read $7.99
 * beside the Android build's $9.99 (owner, 2026-12-04). Change them with the products.
 */
export const DEV_PREVIEW_OFFER: PlanOffer = {
  packages: {
    monthly: {
      plan: "pro",
      period: "monthly",
      priceString: "$9.99",
      price: 9.99,
      productId: "dev_preview_monthly",
      native: {} as never,
      trial: { count: 3, unit: "day", priceString: "$0.00" },
    },
    yearly: {
      plan: "pro",
      period: "yearly",
      priceString: "$79.99",
      price: 79.99,
      pricePerMonth: "$6.67",
      productId: "dev_preview_yearly",
      native: {} as never,
      trial: { count: 3, unit: "day", priceString: "$0.00" },
    },
  },
  unavailable: false,
};
