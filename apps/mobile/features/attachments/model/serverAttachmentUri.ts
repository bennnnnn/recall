/**
 * A draft or card that names the API's copy of a file (http or https), not a file on the phone.
 * Its own module, free of the app's config: the upload model's tests load it without Expo.
 */
export function isServerAttachmentUri(uri: string): boolean {
  return /^https?:\/\//i.test(uri);
}
