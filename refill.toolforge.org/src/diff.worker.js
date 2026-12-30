import { WikEdDiff } from 'wdiff';

self.onmessage = ( event ) => {
	const { original, marked, empty, changes, errors } = event.data;
	const diff = new WikEdDiff();
	diff.config.msg[ 'wiked-diff-empty' ] = empty;
	diff.config.msg.refillChange = ( number ) => changes[ number ] || '#' + number;
	diff.config.msg.refillError = ( number ) => errors[ number ] || '#' + number;
	const html = diff.diff( original, marked );
	// Bound transfer size before copying the result back to the main thread.
	self.postMessage( html.length <= 2 * 1024 * 1024 ? html : null );
};
