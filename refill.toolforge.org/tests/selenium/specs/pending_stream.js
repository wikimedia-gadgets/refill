const http = require( 'node:http' );

describe( 'Results page pending status stream', () => {
	it( 'reconnects after a pending stream ends and renders the completed result', async () => {
		const info = {
			overall: { currentTransform: 'FillRef', percentage: 1 },
			transforms: { FillRef: { percentage: 1, metadata: { count: 0 } } },
			changes: [],
			errors: [],
			origWikicode: 'Original text',
			wikicode: 'Completed text',
			markedWikicode: 'Completed text',
			wikipage: {
				path: '/w/index.php', domain: 'en.wikipedia.org', protocol: 'https',
				upage: 'Example', sourceRevision: 123, editTime: '20260101000000', startTime: '20260102000000'
			}
		};
		let pendingResponse;
		let requestCount = 0;
		const server = http.createServer( ( request, response ) => {
			requestCount++;
			response.writeHead( 200, {
				'Content-Type': 'application/json',
				'Access-Control-Allow-Origin': '*'
			} );
			if ( requestCount === 1 ) {
				pendingResponse = response;
				response.write( '[{"state":"PENDING","info":{}},' );
			} else {
				response.end( JSON.stringify( [ { state: 'SUCCESS', info }, { flag: 'END' } ] ) );
			}
		} );
		await new Promise( ( resolve ) => server.listen( 0, '127.0.0.1', resolve ) );

		let script;
		try {
			script = await browser.addInitScript( ( port ) => {
				const open = XMLHttpRequest.prototype.open;
				XMLHttpRequest.prototype.open = function ( method, url, ...args ) {
					const target = typeof url === 'string' && url.includes( '/statusStream/fixWikipage/selenium-pending' ) ?
						'http://127.0.0.1:' + port + '/stream' : url;
					return open.call( this, method, target, ...args );
				};
			}, server.address().port );
			await browser.url( '/result/fixWikipage/selenium-pending' );
			await expect( $( '.progress-wrapper' ) ).toHaveText( expect.stringContaining( 'Pending' ) );
			await expect( requestCount ).toBe( 1 );

			pendingResponse.end( '{"flag":"END"}]' );
			await expect( $( '.progress-wrapper' ) ).toHaveText( 'Success' );
			await expect( $( '#result-wikicode' ) ).toHaveValue( 'Completed text' );
			await expect( $( '.icon-wrapper .v-progress-circular' ) ).not.toBeExisting();
			await browser.pause( 250 );
			await expect( requestCount ).toBe( 2 );
		} finally {
			if ( pendingResponse && !pendingResponse.writableEnded ) {
				pendingResponse.end();
			}
			if ( script ) {
				await script.remove();
			}
			await new Promise( ( resolve ) => server.close( resolve ) );
		}
	} );
} );
