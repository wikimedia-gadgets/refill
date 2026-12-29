async function mockResult() {
	const inputWikitext = '<ref>Example</ref>';
	const stream = await browser.mock( '**/statusStream/fixWikipage/*' );
	stream.respond( [
		{
			state: 'SUCCESS',
			info: {
				changes: [],
				errors: [],
				origWikicode: inputWikitext,
				wikicode: inputWikitext,
				markedWikicode: inputWikitext,
				transforms: {}
			}
		},
		{ flag: 'END' }
	], {
		fetchResponse: false,
		headers: { 'content-type': 'application/json', 'access-control-allow-origin': '*' }
	} );
	return stream;
}

describe( 'Result page', () => {
	it( 'suggests submitting again once a task has been pending for two minutes', async () => {
		const stream = await browser.mock( '**/statusStream/fixWikipage/*' );
		stream.respond( [ { state: 'PENDING', info: {} }, { flag: 'END' } ], {
			fetchResponse: false,
			headers: { 'content-type': 'application/json', 'access-control-allow-origin': '*' }
		} );
		// Hold the two-minute timer so that the test can fire it without waiting.
		const script = await browser.addInitScript( () => {
			const original = window.setTimeout;
			window.setTimeout = function ( callback, delay, ...args ) {
				if ( delay === 120000 ) {
					window.firePendingTimer = callback;
					return 0;
				}
				return original.call( window, callback, delay, ...args );
			};
		} );
		try {
			await browser.url( '/result/fixWikipage/pending-id' );
			await expect( $( '.progress-description' ) ).toHaveText( 'Waiting for an available worker.' );
			await expect( $( '#submit-again-link' ) ).not.toBeExisting();

			await browser.execute( () => window.firePendingTimer() );
			await expect( $( '.progress-description' ) ).toHaveText(
				'This is taking longer than expected. The task may still be waiting, or it may have been lost. You can keep waiting or submit the page again.'
			);
			await $( '#submit-again-link' ).click();
			await expect( $( '#page-input' ) ).toBeExisting();
		} finally {
			await script.remove();
			await stream.restore();
		}
	} );

	it( 'links to the main page when a task is no longer available', async () => {
		await browser.url( '/result/fixWikipage/expired-id' );
		await expect( $( '.progress-description' ) ).toHaveText(
			'This task is no longer available. Submit the page again to start a new task.'
		);
		await expect( $( '#submit-again-link' ) ).toHaveText( 'Submit the page again' );
	} );

	it( 'renders the translated no-difference message as text', async () => {
		const stream = await mockResult();
		try {
			await browser.url( '/' );
			await browser.execute( () => {
				const mixin = window.app.$.appContext.mixins.find( ( item ) => item.methods && item.methods.msg );
				const original = mixin.methods.msg;
				mixin.methods.msg = function ( ...args ) {
					return args[ 0 ] === 'result-no-difference' ? '<Sin diferencias> & listo' : original.apply( this, args );
				};
				window.app.$router.push( '/result/fixWikipage/test-id' );
			} );
			await expect( $( '.wikEdDiffNoChange' ) ).toHaveText( '<Sin diferencias> & listo' );

			await browser.url( '/result/fixWikipage/test-id' );
			await expect( $( '.wikEdDiffNoChange' ) ).toHaveText( '(No difference)' );
		} finally {
			await stream.restore();
		}
	} );
} );
