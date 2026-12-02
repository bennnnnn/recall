# Dependency compatibility patches

`react-native-vision-camera-mlkit@2.0.1.patch` lets the iOS app build with barcode scanning
off (`app.json` sets `barcodeScanning: false`). Two bridge files use the barcode types without
the `MLKIT_BARCODE_SCANNING` guard the library puts on every other barcode file, so Swift fails
with "cannot find type 'BarcodeScanningOptions'". The patch adds that guard and changes nothing
else. Remove it when the library guards those files itself.

The existing draggable-flatlist patch is separate and remains unchanged.

The gesture-handler 3.3.0 patch (Android crash when a text field was tapped inside the chat
drawer's pan, Galaxy S23 2026-11-07) is gone: gesture-handler 3.4.0 ships the same check
("Fix NPE when a touch cancel callback finishes the handler mid-transition") and the app is on 3.5.1.
