const {
	HTTP_STATUS_OK,
	HTTP_STATUS_ACCEPTED,
	requestApi,
	waitForTaskResult
} = require( '../helpers/backend-api.js' );

describe( 'Fixture-backed access dates', () => {
	it( 'adds an access date only to the URL the citation downloader reached', async () => {
		await browser.url( 'http://localhost:5000/' );
		const web = 'https://example.com/selenium-web';
		const fromRis = 'https://example.com/selenium-doi';
		const submission = await requestApi( '/fixWikipage', 'POST', {
			page: 'Test',
			code: 'en',
			fam: 'wikipedia',
			preferences: { addAccessDates: true },
			wikicode: '<ref>' + web + '</ref>\n<ref>{{Cite journal|doi=10.1038/nature12373}}</ref>'
		} );
		await expect( submission.status ).toBe( HTTP_STATUS_ACCEPTED );
		const response = await waitForTaskResult( submission.data );
		await expect( response.status ).toBe( HTTP_STATUS_OK );
		await expect( response.data.state ).toBe( 'SUCCESS' );
		await expect( response.data.info.errors ).toHaveLength( 0 );
		const [ downloaded, identifier ] = response.data.info.wikicode.split( '\n' );
		await expect( downloaded ).toContain( '|url=' + web + '|' );
		await expect( downloaded ).toMatch( /\|accessdate=[^|}]+/ );
		await expect( identifier ).toContain( '|url=' + fromRis + '|' );
		await expect( identifier ).not.toContain( '|accessdate=' );
	} );
} );
