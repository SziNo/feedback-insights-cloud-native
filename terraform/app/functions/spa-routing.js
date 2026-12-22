// CloudFront Function, viewer request: the React app's routes (/feedback/42) are not files in the bucket.
// A path whose last part has no dot gets the app's index.html; the browser keeps its URL and React Router
// shows the page. Paths with a dot (/assets/index-3f2c1ab.js, /favicon.ico) are files: left as they are.
// Runtime cloudfront-js-2.0: plain JavaScript, no imports, a few milliseconds at most.
function handler(event) {
  var request = event.request;
  var lastPart = request.uri.split("/").pop();

  if (lastPart.indexOf(".") === -1) {
    request.uri = "/index.html";
  }

  return request;
}
