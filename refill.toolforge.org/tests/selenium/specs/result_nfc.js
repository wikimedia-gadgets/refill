describe( 'MediaWiki NFC submission guard', () => {
	it( 'blocks non-NFC text including edits made after success', async () => {
		const original = 'First line\nhttps://example.org/e\u0301';
		const stream = await browser.mock( '**/statusStream/fixWikipage/nfc-test' );
		try {
			stream.respond( [ { state: 'SUCCESS', info: {
				origWikicode: original, wikicode: original, markedWikicode: original,
				wikipage: { path: '/w', domain: 'en.wikipedia.org', protocol: 'https',
					upage: 'Example', editTime: '20200101000000', startTime: '20200102000000' }
			} }, { flag: 'END' } ], { fetchResponse: false, statusCode: 200,
				headers: { 'content-type': 'application/json', 'access-control-allow-origin': '*' } } );
			await browser.url( '/result/fixWikipage/nfc-test' );
			const text = $( '#result-wikicode' );
			const button = $( '#preview-and-save-btn' );
			await expect( text ).toHaveValue( original );
			await expect( button ).toBeDisabled();
			await expect( $( '#result-nfc-warning' ) ).toHaveText( expect.stringContaining( 'line 2' ) );
			// Check that the fixture actually provides a usable edit target.
			await expect( $( 'form.fake-editform' ) ).toHaveAttribute(
				'action', expect.stringContaining( 'en.wikipedia.org' )
			);
			const corrected = 'First line\nhttps://example.org/e%CC%81';
			// Dispatch the native input event used by v-model without depending
			// on platform-specific key entry of percent signs and combining marks.
			const edit = async ( value ) => {
				await browser.execute( ( newValue ) => {
					const field = document.querySelector( '#result-wikicode' );
					field.value = newValue;
					field.dispatchEvent( new Event( 'input', { bubbles: true } ) );
				}, value );
				await expect( $( '#result-wikicode' ) ).toHaveValue( value );
				await expect( $( '#wpTextbox1' ) ).toHaveValue( value );
			};
			await edit( corrected );
			await expect( $( '#result-nfc-warning' ) ).not.toBeExisting();
			await expect( $( '#preview-and-save-btn' ) ).toBeEnabled();
			await edit( original );
			await expect( $( '#preview-and-save-btn' ) ).toBeDisabled();
			await expect( $( '#result-nfc-warning' ) ).toHaveText( expect.stringContaining( 'line 2' ) );
		} finally {
			await stream.restore();
		}
	} );
} );
