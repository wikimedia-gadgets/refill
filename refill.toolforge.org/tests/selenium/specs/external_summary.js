describe( 'External link edit summary', () => {
	it( 'includes both completed counts', async () => {
		const stream = await browser.mock( '**/statusStream/fixWikipage/summary-test' );
		try {
			stream.respond( [ {
				state: 'SUCCESS',
				info: {
					origWikicode: 'Original', wikicode: 'Updated', markedWikicode: 'Updated',
					transforms: { FillRef: { metadata: { count: 2 } }, FillExternal: { metadata: { count: 3 } } }
				}
			}, { flag: 'END' } ], {
				fetchResponse: false, statusCode: 200,
				headers: { 'content-type': 'application/json', 'access-control-allow-origin': '*' }
			} );
			await browser.url( '/result/fixWikipage/summary-test' );
			await expect( $( '.progress-wrapper' ) ).toHaveText( 'Success' );
			await expect( $( 'input[name="wpSummary"]' ) ).toHaveValue( 'Filled in 2 bare references and 3 bare external links with reFill 2' );
		} finally {
			await stream.restore();
		}
	} );
} );
