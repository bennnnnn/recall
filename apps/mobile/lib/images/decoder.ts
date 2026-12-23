/** Share the native bitmap budget across the scanner and attachment picker. */
let available = Promise.resolve();

export async function withImageDecoder<T>(work: () => Promise<T>): Promise<T> {
  const prior = available;
  let release!: () => void;
  available = new Promise<void>((resolve) => { release = resolve; });
  await prior;
  try {
    return await work();
  } finally {
    release();
  }
}
